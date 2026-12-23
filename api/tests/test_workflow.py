import concurrent.futures

import pytest
from sqlalchemy import func, select, text

from app import service, shop, worker
from app.actions import Action
from app.agents import AgentError, AgentRefused, RulesAgent
from app.db import session_factory
from app.models import AuditEvent, Conversation, Job, LedgerEntry, Order

from .conftest import API_KEY, Scripted

MUG = Action(kind="refund", order_number="FH-1042", items=[{"sku": "MUG-SAGE", "quantity": 1}], amount_cents=1800, reason="damaged")
SORRY = "Hello, we're sorry about the mug. We've refunded $18.00 to your card. Fernhollow Goods"


def decide(client, conv, verb="approve", **change):
    body = {"version": conv["version"], "action": conv["action"], "reply": conv["reply"]} if verb == "approve" else {"version": conv["version"]}
    return client.post(f"/api/conversations/{conv['id']}/{verb}", json={**body, **change})


def test_no_ai_mode_handles_an_email_end_to_end(send, client, db):
    conv = send("maya", "Order FH-1042: one of the mugs is broken, refund please.", RulesAgent())
    assert conv["status"] == "sent" and conv["amount_cents"] == 1800 and conv["policy"][0]["id"] == "D1" and conv["facts"]
    steps = [e["action"] for e in client.get(f"/api/conversations/{conv['id']}/history").json()]
    assert steps[:6] == ["email.received", "lookup.orders", "lookup.order", "lookup.delivery", "agent.proposed", "checks.finished"]
    assert {"action.refund", "reply.sent"} <= set(steps)


def test_a_person_can_edit_before_approving(send, client, db):
    conv = send("maya", "Broken", Scripted(MUG, SORRY, person_reason="Not sure"))
    r = decide(client, conv, action={**conv["action"], "amount_cents": 1000}, reply="Hi, here is $10.00 back for the crack.")
    assert r.status_code == 200, r.text
    assert r.json()["edited"] and r.json()["orders"][-0]["number"]
    assert db.get(Order, "FH-1042").refunded_cents == 1000
    edit = db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.edited"))
    assert edit.detail["action"]["before"]["amount_cents"] == 1800 and edit.actor == "agent@example.com"


def test_reject_sends_and_does_nothing(send, client, db):
    conv = send("maya", "Broken", Scripted(MUG, SORRY, person_reason="Not sure"))
    assert decide(client, conv, "reject", reason="Spoke by phone").json()["status"] == "rejected"
    assert db.get(Order, "FH-1042").refunded_cents == 0
    assert not db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == "reply.sent"))
    assert decide(client, conv).status_code == 409


def test_two_people_cant_decide_the_same_email(send, client):
    conv = send("maya", "Broken", Scripted(MUG, SORRY, person_reason="Not sure"))
    assert decide(client, conv, version=conv["version"] - 1).status_code == 409
    assert decide(client, conv).status_code == 200
    assert decide(client, conv).status_code == 409


def test_cancel_and_address_change_really_change_the_order(send, db):
    done = Scripted(Action(kind="cancel", order_number="1051"), "Hello, we've cancelled your order and refunded $29.00 to you.")
    assert send("omar", "cancel", done)["status"] == "sent"
    order = db.get(Order, "FH-1051")
    assert (order.status, order.refunded_cents) == ("cancelled", 2900)
    new = "31 Garden Street, Ashcombe 20131"
    assert send("tom", f"Send it to {new}", Scripted(Action(kind="address_change", order_number="FH-1063", new_address=new),
                                                    "Hello, we've changed the address on your order, as you asked."))["status"] == "sent"
    assert db.get(Order, "FH-1063").address == new


def test_viewers_read_but_dont_act(send, as_role):
    conv = send("maya", "Broken", Scripted(MUG, SORRY, person_reason="Not sure"))
    viewer = as_role("viewer")
    assert viewer.get(f"/api/conversations/{conv['id']}").status_code == 200
    assert decide(viewer, conv).status_code == 403
    assert viewer.post("/api/automation", json={"paused": True}).status_code == 403
    assert viewer.get("/api/audit").status_code == 403


def test_requests_without_our_header_are_refused(client):
    assert client.post("/api/automation", json={"paused": True}, headers={"x-requested-with": ""}).status_code == 403


def test_a_failing_agent_hands_over_to_a_person(send, db, client):
    class Broken:
        name = "claude"

        def __init__(self, error):
            self.error = error

        def decide(self, *_):
            raise self.error

    conv = send("maya", "Hi", Broken(AgentRefused("The AI declined to answer this email.")))
    assert conv["status"] == "waiting" and conv["action"]["kind"] == "none" and conv["why_waiting"]
    r = client.post("/api/conversations", json={"sender": shop.email("omar"), "subject": "", "body": "Hi"})
    for _ in range(4):
        db.execute(text("UPDATE jobs SET run_after = now()"))
        db.commit()
        assert worker.process_one(Broken(AgentError("no")))
    assert client.get(f"/api/conversations/{r.json()['id']}").json()["status"] == "waiting"
    assert db.scalar(select(Job.status).order_by(Job.id.desc()).limit(1)) == "dead"


def test_a_crashed_workers_job_is_picked_up_and_acts_once(client, db):
    client.post("/api/conversations", json={"sender": shop.email("maya"), "subject": "", "body": "Broken"})
    with session_factory()() as other:
        assert worker.claim(other)  # this worker now "dies"
    assert not worker.process_one(Scripted(MUG, SORRY))
    db.execute(text("UPDATE jobs SET locked_until = now() - interval '1 second'"))
    db.commit()
    assert worker.process_one(Scripted(MUG, SORRY))
    assert not worker.process_one(Scripted(MUG, SORRY))
    assert db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.order_number == "FH-1042")) == 1


def test_many_workers_at_once_refund_one_item_once(client, db):
    for _ in range(8):
        client.post("/api/conversations", json={"sender": shop.email("maya"), "subject": "", "body": "Towel torn"})
    towel = Action(kind="refund", order_number="FH-1042", items=[{"sku": "TOWEL-LIN", "quantity": 1}], amount_cents=1200, reason="damaged")
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        assert all(pool.map(lambda _: worker.process_one(Scripted(towel, SORRY.replace("18.00", "12.00"))), range(8)))
    assert db.get(Order, "FH-1042").refunded_cents == 1200
    states = dict(db.execute(select(Conversation.status, func.count()).group_by(Conversation.status)).all())
    assert states == {"sent": 1, "waiting": 7}


def test_people_approving_at_once_refund_one_item_once(send, as_role, db):
    convs = [send("maya", "Broken", Scripted(MUG.model_copy(update={"items": Action(items=[{"sku": "MUG-SAGE", "quantity": 2}]).items, "amount_cents": 3600}),
                                              SORRY, person_reason="x")) for _ in range(4)]
    clients = [as_role("agent") for _ in convs]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda p: decide(*p).status_code, zip(clients, convs, strict=True)))
    assert codes == [200, 422, 422, 422] and db.get(Order, "FH-1042").refunded_cents == 3600


def test_settings_change_the_policy_and_the_rules_together(send, as_role):
    admin = as_role("admin")
    now = admin.get("/api/settings").json()
    body = {"version": now["version"], "limits": {**now["limits"], "auto_limit_cents": 1000, "damage_days": 2},
            "policy": {p["id"]: p["text"] for p in now["policy"]}}
    saved = admin.put("/api/settings", json=body)
    assert saved.status_code == 200 and "within 2 days" in next(p["rendered"] for p in saved.json()["policy"] if p["id"] == "D1")
    assert admin.put("/api/settings", json=body).status_code == 409
    conv = send("maya", "Broken", Scripted(MUG, SORRY))
    assert {c["code"] for c in conv["checks"] if not c["ok"]} == {"limit", "supported"}
    log = admin.get("/api/audit").json()
    assert any(e["action"] == "settings.changed" and "auto_limit_cents" in e["detail"]["changes"] for e in log)


def test_settings_reject_nonsense_and_non_admins(client, as_role):
    now = client.get("/api/settings").json()
    body = {"version": now["version"], "limits": now["limits"], "policy": {p["id"]: p["text"] for p in now["policy"]}}
    assert client.put("/api/settings", json=body).status_code == 403
    admin = as_role("admin")
    assert admin.put("/api/settings", json={**body, "limits": {**now["limits"], "auto_limit_cents": -1}}).status_code == 422
    assert admin.put("/api/settings", json={**body, "policy": {**body["policy"], "R1": "Within {password} days"}}).status_code == 422


def test_mail_api_needs_the_key_and_unconfirmed_senders_wait(client, db):
    body = {"sender": shop.email("maya"), "name": "Maya", "subject": "Broken", "body": "Mug broken"}
    assert client.post("/api/v1/emails", json=body).status_code == 401
    r = client.post("/api/v1/emails", json=body, headers={"authorization": f"Bearer {API_KEY}"})
    assert r.status_code == 201
    worker.process_one(Scripted(MUG, SORRY))
    conv = client.get(f"/api/conversations/{r.json()['id']}").json()
    assert conv["status"] == "waiting" and [c["code"] for c in conv["checks"] if not c["ok"]] == ["sender"]


def test_insights_count_what_happened(send, client):
    send("maya", "Broken", Scripted(MUG, SORRY))
    waiting = send("maya", "Again", Scripted(MUG, SORRY))
    decide(client, waiting, "reject", reason="Already done")
    r = client.get("/api/insights").json()
    assert (r["emails"], r["automatic"], r["rejected"], r["auto_refund_cents"]) == (2, 1, 1, 1800)
    assert {"label": "Second claim in 30 days", "count": 1} in r["stops"]


@pytest.mark.parametrize("path", ["/api/conversations", "/api/settings", "/api/insights", "/api/me"])
def test_signed_out_people_see_nothing(client, path):
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_preview_shows_the_checks_for_an_edit(send, client):
    conv = send("elena", "Lamp broken", Scripted(Action(kind="refund", order_number="FH-1101", items=[{"sku": "LAMP-BRASS", "quantity": 1}],
                                                         include_shipping=True, amount_cents=13300, reason="damaged"), "Hello, we've refunded $133.00 to you."))
    r = client.post(f"/api/conversations/{conv['id']}/check", json={"action": {**conv["action"], "amount_cents": 99999}, "reply": conv["reply"]}).json()
    assert [c["code"] for c in r["checks"] if c["level"] == "block" and not c["ok"]] == ["within_total"]
    assert service.now()
