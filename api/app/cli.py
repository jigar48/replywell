"""Admin commands.

    python -m app.cli create-user EMAIL NAME ROLE    (reads the password from stdin)
    python -m app.cli seed-demo                      (needs DEMO_MODE=true)
"""
import getpass
import os
import sys
from datetime import timedelta

from sqlalchemy import func, select

from . import service, shop
from .cases import BY_ID, DEMO
from .config import get_settings
from .db import session_factory
from .models import Conversation, Customer, User
from .security import audit, hash_password

ROLES = ("admin", "agent", "viewer")


def create_user(db, email, name, role, password):
    if role not in ROLES:
        sys.exit(f"Role must be one of: {', '.join(ROLES)}")
    if len(password) < 12:
        sys.exit("Use a password of at least 12 characters.")
    db.add(User(email=email.strip().lower(), name=name, role=role, password_hash=hash_password(password)))
    audit(db, "cli", "user.created", email=email.strip().lower(), role=role)
    db.commit()


def seed_demo():
    if not get_settings().demo_mode:
        sys.exit("Set DEMO_MODE=true to seed demo data.")
    password = os.environ.get("DEMO_PASSWORD") or sys.exit("Set DEMO_PASSWORD.")
    with session_factory()() as db:
        for role in ROLES:
            email = f"{role}@example.com"
            if not db.scalar(select(User).where(User.email == email)):
                create_user(db, email, f"Demo {role}", role, password)
        if not db.scalar(select(func.count()).select_from(Customer)):
            shop.seed(db, service.now())
            audit(db, "cli", "demo.seeded")
            db.commit()
        if not db.scalar(select(func.count()).select_from(Conversation)):
            for i, case in enumerate(BY_ID[x] for x in DEMO):
                conv = service.receive(db, sender=case.sender, name=case.name, subject=case.subject, body=case.body, source="sample",
                                       actor="cli", verified=case.verified)
                conv.received_at = service.now() - timedelta(minutes=9 * (len(DEMO) - i) + 3)
                db.commit()
    print("Demo data is ready.")


def main():
    match sys.argv[1:]:
        case ["create-user", email, name, role]:
            password = getpass.getpass() if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
            with session_factory()() as db:
                create_user(db, email, name, role, password)
        case ["seed-demo"]:
            seed_demo()
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
