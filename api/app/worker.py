"""Background jobs on a Postgres queue. Run as many copies as you like: python -m app.worker"""
import logging
import os
import signal
import threading
from datetime import timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import service
from .agents import Agent, AgentRefused, build_agent
from .config import get_settings
from .db import session_factory
from .models import Job
from .service import now

log = logging.getLogger("replywell.worker")


def claim(db: Session) -> Job | None:
    """Take one job. A running job whose lease expired belonged to a worker that died."""
    job = db.scalar(select(Job).where(or_(
        and_(Job.status == "ready", Job.run_after <= now()),
        and_(Job.status == "running", Job.locked_until < now()),
    )).order_by(Job.run_after, Job.id).limit(1).with_for_update(skip_locked=True))
    if job:
        job.status, job.attempts = "running", job.attempts + 1
        job.locked_until = now() + timedelta(seconds=get_settings().job_lease_seconds)
    db.commit()
    return job


def _still_ours(db: Session, job: Job) -> Job | None:
    """Lock the job, unless its lease ran out and another worker picked it up."""
    return db.scalar(select(Job).where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
                     .with_for_update().execution_options(populate_existing=True))


def run(db: Session, job: Job, agent: Agent):
    conv = service.get_conversation(db, job.conversation_id, lock=True)
    if conv.status in ("queued", "working"):
        conv.status = "working"
        db.commit()
        decision, usage, lookup, policy = service.draft(db, conv, agent)
        db.commit()
        # One transaction: the action, the reply, the log and the finished job all happen, or none do.
        if not (ours := _still_ours(db, job)):
            db.rollback()
            return
        conv = service.get_conversation(db, conv.id, lock=True)
        service.settle(db, conv, decision, usage, lookup, policy, agent.name)
    else:
        ours = _still_ours(db, job)
    if ours:
        ours.status, ours.last_error = "done", None
    db.commit()


def process_one(agent: Agent) -> bool:
    with session_factory()() as db:
        job = claim(db)
        if not job:
            return False
        try:
            run(db, job, agent)
        except Exception as e:  # any failure must release the job
            db.rollback()
            # The type only: exception messages can contain customer data.
            log.warning("job %s attempt %s failed: %s", job.id, job.attempts, type(e).__name__)
            _fail(db, job, e)
        return True


def _fail(db: Session, job: Job, error: Exception):
    ours = _still_ours(db, job)
    if not ours:
        db.rollback()
        return
    ours.last_error = type(error).__name__
    if isinstance(error, AgentRefused) or ours.attempts >= get_settings().job_max_attempts:
        ours.status = "dead"
        why = str(error) if isinstance(error, AgentRefused) else "The agent failed after several attempts."
        service.hand_over(db, service.get_conversation(db, ours.conversation_id, lock=True), why)
    else:
        ours.status = "ready"
        ours.run_after = now() + timedelta(seconds=min(5 * 2 ** ours.attempts, 600))
    db.commit()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    agent = build_agent(get_settings())
    if agent.name == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        log.warning("ANTHROPIC_API_KEY is not set; emails will go to a person unless another Anthropic credential is available")
    log.info("worker started with agent=%s", agent.name)
    while not stop.is_set():
        try:
            busy = process_one(agent)
        except Exception as e:  # e.g. the database is restarting
            log.error("worker loop error: %s", type(e).__name__)
            busy = False
        if not busy:
            stop.wait(1)


if __name__ == "__main__":
    main()
