"""Everything that happens to an email: drafting, checking, acting, approving. Every state change is here, and each one is logged."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import guard
from .actions import Action
from .agents import Agent, Decision, Email, Usage
from .lookup import Lookup
from .models import AgentRun, AuditEvent, Conversation, Job, LedgerEntry, Order, ShopSettings
from .policy import Limits, bad_placeholders, default_limits, default_policy, render
from .security import audit

SYSTEM = "system"


def now() -> datetime:
    return datetime.now(UTC)


def shop_settings(db: Session, *, lock: bool = False) -> ShopSettings:
    query = select(ShopSettings).where(ShopSettings.id == 1)
    if lock:
        # Actions run one at a time while this row is held, so a pause or a daily limit can't be raced.
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if not row:
        row = ShopSettings(id=1, version=1, paused=False, limits=default_limits().model_dump(), policy=default_policy())
        db.add(row)
        db.flush()
    return row


def receive(db: Session, *, sender: str, name: str, subject: str, body: str, source: str, actor: str, verified: bool = True) -> Conversation:
    conv = Conversation(id=uuid.uuid4(), from_email=sender.strip().lower(), from_name=name.strip() or sender, subject=subject.strip(),
                        body=body.strip(), source=source, sender_verified=verified)
    db.add(conv)
    db.flush()
    db.add(Job(conversation_id=conv.id))
    audit(db, actor, "email.received", conv.id, sender=conv.from_email, subject=conv.subject, source=source)
    db.commit()
    return conv


def get_conversation(db: Session, conversation_id: uuid.UUID, *, lock: bool = False) -> Conversation:
    query = select(Conversation).where(Conversation.id == conversation_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    conv = db.scalar(query)
    if not conv:
        raise HTTPException(404, "Conversation not found.")
    return conv


# --- drafting ---------------------------------------------------------------

def draft(db: Session, conv: Conversation, agent: Agent) -> tuple[Decision, Usage, Lookup, list[dict]]:
    """Ask the agent. This only reads."""
    settings = shop_settings(db)
    limits = Limits(**settings.limits)
    policy = render(settings.policy, limits)
    lookup = Lookup(db, conv.from_email, now(), limits)
    decision, usage = agent.decide(Email(conv.from_email, conv.from_name, conv.subject, conv.body), lookup, policy)
    return decision, usage, lookup, policy


def context(db: Session, conv: Conversation, settings: ShopSettings, decision: Decision | None = None) -> guard.Context:
    limits = Limits(**settings.limits)
    lookup = Lookup(db, conv.from_email, now(), limits)
    auto = select(LedgerEntry).where(LedgerEntry.automatic, LedgerEntry.kind != "address_change").subquery()
    customer_id = lookup.customer.id if lookup.customer else 0
    count = db.scalar(select(func.count()).select_from(auto).where(
        auto.c.customer_id == customer_id, auto.c.kind.in_(["refund", "replacement"]), auto.c.at > now() - timedelta(days=30)))
    today = db.scalar(select(func.coalesce(func.sum(auto.c.value_cents), 0)).where(auto.c.at > now() - timedelta(days=1)))
    return guard.Context(
        lookup=lookup, limits=limits, subject=conv.subject, body=conv.body, sender=conv.from_email,
        sender_verified=conv.sender_verified, paused=settings.paused, auto_count=count, auto_today_cents=today,
        person_reason=decision.person_reason if decision else None, suspicious=bool(decision and decision.suspicious))


def settle(db: Session, conv: Conversation, decision: Decision, usage: Usage, lookup: Lookup, policy: list[dict], agent_name: str):
    """Save the draft, check it, and run it only if every check passes. The caller commits."""
    for step in lookup.steps:
        audit(db, SYSTEM, f"lookup.{step['step']}", conv.id, **{k: v for k, v in step.items() if k != "step"})
    settings = shop_settings(db, lock=True)
    ctx = context(db, conv, settings, decision)
    action = guard.normalize(decision.action, ctx.lookup)
    used = set(decision.fact_ids)
    conv.summary, conv.reply, conv.action = decision.summary, decision.reply, action.model_dump()
    conv.draft_reply, conv.draft_action, conv.drafted_at = conv.reply, conv.action, now()
    conv.facts = [{**f, "used": f["id"] in used} for f in lookup.facts]
    conv.policy = [{"id": p["id"], "text": p["text"]} for p in policy if p["id"] in decision.policy_ids]
    conv.checks = guard.run_checks(action, decision.reply, ctx)
    db.add(AgentRun(conversation_id=conv.id, agent=agent_name, model=usage.model, input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens, cost_usd=usage.cost_usd, latency_ms=usage.latency_ms))
    audit(db, SYSTEM, "agent.proposed", conv.id, agent=agent_name, model=usage.model, action=conv.action, reply=decision.reply,
          policy_version=settings.version, policy=decision.policy_ids)
    failed = [c for c in conv.checks if not c["ok"]]
    audit(db, SYSTEM, "checks.finished", conv.id, passed=len(conv.checks) - len(failed), stopped_by=[c["problem"] for c in failed])
    conv.version += 1
    if guard.can_run_automatically(conv.checks):
        carry_out(db, conv, action, ctx.lookup, SYSTEM)
    else:
        conv.status = "waiting"


def hand_over(db: Session, conv: Conversation, why: str):
    """The agent couldn't produce a draft, so a person writes the reply."""
    settings = shop_settings(db)
    decision = Decision("The agent couldn't draft a reply.", Action(), "", person_reason=why)
    conv.summary, conv.reply, conv.action = decision.summary, "", Action().model_dump()
    conv.draft_reply = conv.draft_action = None
    conv.checks = guard.run_checks(Action(), "", context(db, conv, settings, decision))
    conv.facts, conv.policy, conv.status = [], [], "waiting"
    conv.version += 1
    audit(db, SYSTEM, "agent.failed", conv.id, reason=why)


# --- acting -----------------------------------------------------------------

def carry_out(db: Session, conv: Conversation, action: Action, lookup: Lookup, actor: str):
    """Do the action and send the reply, together. Blocks are checked again here, on locked rows, whoever asked."""
    if action.kind != "none":
        order = db.scalar(select(Order).where(Order.number == action.order_number).with_for_update().execution_options(populate_existing=True))
        if order:
            db.refresh(order, ["ledger"])
        stopped = [c for c in guard.blocks(action, lookup) if not c.ok]
        if stopped or not order:
            raise HTTPException(422, " ".join(c.detail for c in stopped) or "Order not found.")
        amount = action.amount_cents if action.kind in guard.MONEY_BACK else 0
        entry = LedgerEntry(
            conversation_id=conv.id, order_number=order.number, customer_id=order.customer_id, kind=action.kind,
            items=[i.model_dump() for i in action.items], includes_shipping=action.include_shipping, amount_cents=amount,
            value_cents=guard.value_at_stake(action, order), automatic=actor == SYSTEM, actor=actor, at=now())
        db.add(entry)
        order.refunded_cents += amount
        before = order.address
        if action.kind == "cancel":
            order.status = "cancelled"
        if action.kind == "address_change":
            order.address = action.new_address
        audit(db, actor, f"action.{action.kind}", conv.id, order=order.number, amount_cents=amount, items=entry.items, simulated=True,
              **({"before": before, "after": order.address} if action.kind == "address_change" else {}))
    conv.status, conv.decided_at, conv.decided_by = "sent", now(), actor
    audit(db, actor, "reply.sent", conv.id, to=conv.from_email, reply=conv.reply, simulated=True)
    db.flush()


def _open(db: Session, conversation_id, version: int) -> Conversation:
    conv = get_conversation(db, conversation_id, lock=True)
    if conv.status != "waiting":
        raise HTTPException(409, "This conversation is not waiting for a decision.")
    if conv.version != version:
        raise HTTPException(409, "Someone else changed this conversation. Reload it to see the latest version.")
    conv.version += 1
    return conv


def preview(db: Session, conv: Conversation, action: Action, reply: str) -> tuple[Action, list[dict]]:
    ctx = context(db, conv, shop_settings(db))
    action = guard.normalize(action, ctx.lookup)
    # What the agent said about the email doesn't change when a person edits the draft.
    kept = [c for c in conv.checks if c["code"] in ("agent_sure", "no_tricks")]
    fresh = [c for c in guard.run_checks(action, reply, ctx) if c["code"] not in {k["code"] for k in kept}]
    return action, fresh + kept


def approve(db: Session, conversation_id, actor: str, *, version: int, action: Action, reply: str) -> Conversation:
    conv = _open(db, conversation_id, version)
    if len(reply.strip()) < 2:
        raise HTTPException(422, "Write a reply first.")
    shop_settings(db, lock=True)
    action, checks = preview(db, conv, action, reply)
    if stopped := [c for c in checks if c["level"] == "block" and not c["ok"]]:
        raise HTTPException(422, " ".join(c["detail"] for c in stopped))
    changed = {}
    if action.model_dump() != conv.action:
        changed["action"] = {"before": conv.action, "after": action.model_dump()}
    if reply.strip() != conv.reply:
        changed["reply"] = {"before": conv.reply, "after": reply.strip()}
    if changed:
        audit(db, actor, "draft.edited", conv.id, **changed)
    conv.action, conv.reply, conv.checks = action.model_dump(), reply.strip(), checks
    audit(db, actor, "draft.approved", conv.id, edited=sorted(changed), overruled=[c["problem"] for c in checks if not c["ok"]])
    carry_out(db, conv, action, context(db, conv, shop_settings(db)).lookup, actor)
    db.commit()
    return conv


def reject(db: Session, conversation_id, actor: str, *, version: int, reason: str) -> Conversation:
    conv = _open(db, conversation_id, version)
    conv.status, conv.decided_at, conv.decided_by, conv.reject_reason = "rejected", now(), actor, reason
    audit(db, actor, "draft.rejected", conv.id, reason=reason)
    db.commit()
    return conv


def redraft(db: Session, conversation_id, actor: str, *, version: int) -> Conversation:
    conv = _open(db, conversation_id, version)
    conv.status = "queued"
    db.add(Job(conversation_id=conv.id))
    audit(db, actor, "draft.requested", conv.id)
    db.commit()
    return conv


# --- settings ---------------------------------------------------------------

def set_paused(db: Session, actor: str, paused: bool) -> ShopSettings:
    row = shop_settings(db, lock=True)
    if row.paused != paused:
        row.paused = paused
        audit(db, actor, "automation.paused" if paused else "automation.resumed")
    db.commit()
    return row


def save_settings(db: Session, actor: str, *, version: int, limits: Limits, policy: dict[str, str]) -> ShopSettings:
    row = shop_settings(db, lock=True)
    if row.version != version:
        raise HTTPException(409, "Someone else changed the settings. Reload the page.")
    if set(policy) != {p["id"] for p in row.policy}:
        raise HTTPException(422, "Policy lines can be reworded but not added or removed here.")
    for key, text in policy.items():
        if bad := bad_placeholders(text):
            raise HTTPException(422, f"{key}: unknown placeholder {{{bad[0]}}}.")
    changes = {k: {"before": row.limits[k], "after": v} for k, v in limits.model_dump().items() if row.limits[k] != v}
    changes |= {p["id"]: {"before": p["text"], "after": policy[p["id"]].strip()} for p in row.policy if p["text"] != policy[p["id"]].strip()}
    if changes:
        row.limits = limits.model_dump()
        row.policy = [{**p, "text": policy[p["id"]].strip()} for p in row.policy]
        row.version += 1
        audit(db, actor, "settings.changed", None, version=row.version, changes=changes)
    db.commit()
    return row


def history(db: Session, conversation_id) -> list[AuditEvent]:
    return list(db.scalars(select(AuditEvent).where(AuditEvent.conversation_id == conversation_id).order_by(AuditEvent.id)))
