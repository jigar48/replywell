import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import guard, service
from .actions import KIND_LABELS, REASON_LABELS, Action
from .config import get_settings
from .db import get_db
from .lookup import Lookup
from .models import AgentRun, AuditEvent, Conversation, Customer, LedgerEntry, User
from .policy import LIMIT_LABELS, SHOP, Limits, currency, render
from .security import COOKIE, admin, audit, current_user, integration, login, logout, support

settings = get_settings()
_docs = settings.environment == "development"
app = FastAPI(title="Replywell", docs_url="/api/docs" if _docs else None, redoc_url=None,
              openapi_url="/api/openapi.json" if _docs else None)
Db = Annotated[Session, Depends(get_db)]
AnyUser = Annotated[User, Depends(current_user)]
Support = Annotated[User, Depends(support)]
Admin = Annotated[User, Depends(admin)]


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("cache-control", "no-store")
    response.headers["x-content-type-options"] = "nosniff"
    return response


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Body):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class DraftIn(Body):
    action: Action
    reply: str = Field(max_length=8000)


class ApproveIn(DraftIn):
    version: int


class RejectIn(Body):
    version: int
    reason: str = Field(min_length=3, max_length=500)


class VersionIn(Body):
    version: int


class PauseIn(Body):
    paused: bool


class SettingsIn(Body):
    version: int
    limits: Limits
    policy: dict[str, Annotated[str, Field(min_length=3, max_length=1000)]]


class TestEmailIn(Body):
    sender: str = Field(min_length=3, max_length=254)
    subject: str = Field(max_length=300)
    body: str = Field(min_length=1, max_length=10_000)


class EmailIn(TestEmailIn):
    name: str = Field("", max_length=120)
    sender_verified: bool = False  # your mail system must say that SPF, DKIM or DMARC passed


def user_out(user: User, db: Session):
    return {"email": user.email, "name": user.name, "role": user.role, "demo": settings.demo_mode, "agent": settings.agent,
            "currency": currency(), "paused": service.shop_settings(db).paused}


def summary(c: Conversation):
    failed = [x for x in c.checks if not x["ok"]]
    return {"id": c.id, "from_name": c.from_name, "from_email": c.from_email, "subject": c.subject, "status": c.status,
            "summary": c.summary, "received_at": c.received_at, "decided_at": c.decided_at, "decided_by": c.decided_by,
            "kind": (c.action or {}).get("kind"), "kind_label": KIND_LABELS.get((c.action or {}).get("kind", "")),
            "amount_cents": (c.action or {}).get("amount_cents", 0), "why_waiting": failed[0]["problem"] if failed else None,
            "tricky": any(x["code"] == "no_tricks" for x in failed)}


def order_out(o):
    done, shipping_done = guard.settled(o)
    return {"number": o.number, "status": o.status, "placed_at": o.placed_at, "delivered_at": o.delivered_at, "promised_at": o.promised_at,
            "address": o.address, "shipping_method": o.shipping_method, "shipping_cents": o.shipping_cents, "shipping_refunded": shipping_done,
            "total_cents": o.total_cents, "refunded_cents": o.refunded_cents, "note": o.note, "tracking": o.tracking,
            "items": [{"sku": i.sku, "name": i.name, "quantity": i.quantity, "unit_cents": i.unit_cents, "settled": done[i.sku]} for i in o.items],
            "latest": {"at": o.events[-1].at, "text": o.events[-1].text} if o.events else None}


def detail(db: Session, c: Conversation):
    lookup = Lookup(db, c.from_email, service.now(), Limits(**service.shop_settings(db).limits))
    return {**summary(c), "version": c.version, "body": c.body, "sender_verified": c.sender_verified, "reply": c.reply, "action": c.action,
            "edited": bool(c.draft_action) and (c.draft_action != c.action or c.draft_reply != c.reply),
            "facts": c.facts, "policy": c.policy, "checks": c.checks, "reject_reason": c.reject_reason,
            "orders": [order_out(o) for o in lookup.orders.values()], "kinds": KIND_LABELS, "reasons": REASON_LABELS}


# --- health and sign-in ---

@app.get("/api/health")
def health(db: Db):
    db.execute(text("SELECT 1"))
    return {"ok": True}


@app.post("/api/login")
def sign_in(body: LoginIn, response: Response, db: Db):
    user, token = login(db, body.email, body.password)
    response.set_cookie(COOKIE, token, max_age=settings.session_hours * 3600, httponly=True,
                        secure=settings.cookie_secure, samesite="lax", path="/")
    return user_out(user, db)


@app.post("/api/logout")
def sign_out(response: Response, user: AnyUser, db: Db, token: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    logout(db, token)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(user: AnyUser, db: Db):
    return user_out(user, db)


# --- conversations ---

TABS = {"waiting": ["queued", "working", "waiting"], "sent": ["sent"], "rejected": ["rejected"]}


@app.get("/api/conversations")
def list_conversations(user: AnyUser, db: Db, tab: Literal["waiting", "sent", "rejected"] = "waiting",
                       limit: Annotated[int, Query(ge=1, le=200)] = 100):
    # Oldest first while waiting, so nobody is forgotten; newest first in the archives.
    order = Conversation.received_at.asc() if tab == "waiting" else Conversation.decided_at.desc()
    rows = db.scalars(select(Conversation).where(Conversation.status.in_(TABS[tab])).order_by(order).limit(limit))
    counts = dict(db.execute(select(Conversation.status, func.count()).group_by(Conversation.status)).all())
    return {"conversations": [summary(c) for c in rows], "counts": {k: sum(counts.get(s, 0) for s in v) for k, v in TABS.items()}}


@app.post("/api/conversations", status_code=201)
def try_email(body: TestEmailIn, user: Support, db: Db):
    if not settings.demo_mode:
        raise HTTPException(403, "Test emails are only available in the demo.")
    sender = body.sender.strip().lower()
    name = db.scalar(select(Customer.name).where(Customer.email == sender)) or sender.split("@")[0].replace(".", " ").title()
    return {"id": service.receive(db, sender=sender, name=name, subject=body.subject or "(no subject)", body=body.body,
                                  source="test", actor=user.email).id}


@app.get("/api/customers")
def customers(user: Support, db: Db):
    return [{"name": c.name, "email": c.email} for c in db.scalars(select(Customer).order_by(Customer.name))]


@app.get("/api/conversations/{conversation_id}")
def read_conversation(conversation_id: uuid.UUID, user: AnyUser, db: Db):
    c = service.get_conversation(db, conversation_id)
    # The page polls; log one view per person per 10 minutes.
    recent = db.scalar(select(AuditEvent.id).where(
        AuditEvent.conversation_id == c.id, AuditEvent.actor == user.email, AuditEvent.action == "conversation.viewed",
        AuditEvent.at > service.now() - timedelta(minutes=10)).limit(1))
    if not recent:
        audit(db, user.email, "conversation.viewed", c.id)
        db.commit()
    return detail(db, c)


@app.post("/api/conversations/{conversation_id}/check")
def check_draft(conversation_id: uuid.UUID, body: DraftIn, user: Support, db: Db):
    action, checks = service.preview(db, service.get_conversation(db, conversation_id), body.action, body.reply)
    return {"action": action, "checks": checks}


@app.post("/api/conversations/{conversation_id}/approve")
def approve(conversation_id: uuid.UUID, body: ApproveIn, user: Support, db: Db):
    return detail(db, service.approve(db, conversation_id, user.email, version=body.version, action=body.action, reply=body.reply))


@app.post("/api/conversations/{conversation_id}/reject")
def reject(conversation_id: uuid.UUID, body: RejectIn, user: Support, db: Db):
    return detail(db, service.reject(db, conversation_id, user.email, version=body.version, reason=body.reason))


@app.post("/api/conversations/{conversation_id}/redraft")
def redraft(conversation_id: uuid.UUID, body: VersionIn, user: Support, db: Db):
    return detail(db, service.redraft(db, conversation_id, user.email, version=body.version))


@app.get("/api/conversations/{conversation_id}/history")
def conversation_history(conversation_id: uuid.UUID, user: AnyUser, db: Db):
    return [event_out(e) for e in service.history(db, conversation_id)]


# --- policy, limits and the pause switch ---

def settings_out(row):
    limits = Limits(**row.limits)
    rendered = {p["id"]: p["text"] for p in render(row.policy, limits)}
    return {"version": row.version, "paused": row.paused, "limits": row.limits, "labels": LIMIT_LABELS, "shop": SHOP,
            "currency": currency(),
            "policy": [{**p, "rendered": rendered[p["id"]]} for p in row.policy]}


@app.get("/api/settings")
def read_settings(user: AnyUser, db: Db):
    return settings_out(service.shop_settings(db))


@app.put("/api/settings")
def write_settings(body: SettingsIn, user: Admin, db: Db):
    return settings_out(service.save_settings(db, user.email, version=body.version, limits=body.limits, policy=body.policy))


@app.post("/api/automation")
def automation(body: PauseIn, user: Support, db: Db):
    if not body.paused and user.role != "admin":
        raise HTTPException(403, "Anyone on the team can pause, but only an admin can resume.")
    return settings_out(service.set_paused(db, user.email, body.paused))


# --- insights and audit ---

@app.get("/api/insights")
def insights(user: AnyUser, db: Db, days: Annotated[int, Query(ge=1, le=365)] = 30):
    since = service.now() - timedelta(days=days)
    rows = db.scalars(select(Conversation).where(Conversation.received_at >= since)).all()
    auto = [c for c in rows if c.status == "sent" and c.decided_by == service.SYSTEM]
    by_person = [c for c in rows if c.status == "sent" and c.decided_by != service.SYSTEM]
    drafted = [c for c in by_person if c.draft_action]
    unchanged = sum(c.draft_action == c.action and c.draft_reply == c.reply for c in drafted)
    # Every check that failed on the agent's own draft, from the log, so later edits don't change it.
    stops: dict[str, int] = {}
    for labels in db.scalars(select(AuditEvent.detail["stopped_by"]).where(AuditEvent.action == "checks.finished", AuditEvent.at >= since)):
        for label in labels:
            stops[label] = stops.get(label, 0) + 1
    ledger = dict(db.execute(select(LedgerEntry.automatic, func.sum(LedgerEntry.amount_cents)).where(
        LedgerEntry.at >= since, LedgerEntry.conversation_id.is_not(None)).group_by(LedgerEntry.automatic)).all())
    runs, cost, latency = db.execute(select(
        func.count(), func.coalesce(func.sum(AgentRun.cost_usd), 0),
        func.percentile_cont(0.5).within_group(AgentRun.latency_ms)).where(AgentRun.created_at >= since)).one()
    kinds: dict[str, dict] = {}
    for c in rows:
        if c.status == "sent":
            k = kinds.setdefault(KIND_LABELS[c.action["kind"]], {"automatic": 0, "person": 0})
            k["automatic" if c.decided_by == service.SYSTEM else "person"] += 1
    return {"days": days, "emails": len(rows), "automatic": len(auto), "approved": len(by_person),
            "rejected": sum(c.status == "rejected" for c in rows), "waiting": sum(c.status in TABS["waiting"] for c in rows),
            "unchanged": unchanged, "drafted": len(drafted), "auto_refund_cents": ledger.get(True) or 0,
            "person_refund_cents": ledger.get(False) or 0, "cost_usd": cost, "cost_per_email": cost / runs if runs else None,
            "median_latency_ms": latency, "agent": settings.agent,
            "stops": [{"label": k, "count": v} for k, v in sorted(stops.items(), key=lambda x: (-x[1], x[0]))],
            "kinds": [{"label": k, **v} for k, v in sorted(kinds.items())]}


def event_out(e: AuditEvent):
    return {"id": e.id, "at": e.at, "actor": e.actor, "action": e.action, "conversation_id": e.conversation_id, "detail": e.detail}


@app.get("/api/audit")
def audit_log(user: Admin, db: Db, before: int | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 100):
    query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if before:
        query = query.where(AuditEvent.id < before)
    return [event_out(e) for e in db.scalars(query)]


# --- API for a mail system (bearer key) ---

@app.post("/api/v1/emails", status_code=201)
def ingest(body: EmailIn, db: Db, actor: Annotated[str, Depends(integration)]):
    return {"id": service.receive(db, sender=body.sender, name=body.name, subject=body.subject or "(no subject)", body=body.body,
                                  source="api", actor=actor, verified=body.sender_verified).id}
