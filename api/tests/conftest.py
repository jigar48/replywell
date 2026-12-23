import os

BASE = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://replywell:replywell@localhost:5432/replywell_test")
API_KEY = "test-integration-key-0123456789"
os.environ.update(DATABASE_URL=BASE, AGENT="rules", ENVIRONMENT="development", COOKIE_SECURE="false",
                  INTEGRATION_API_KEY=API_KEY, DEMO_MODE="true")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402

from app import service, shop, worker  # noqa: E402
from app.actions import Action  # noqa: E402
from app.agents import Decision, Usage  # noqa: E402
from app.db import engine, session_factory  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def schema():
    url = make_url(BASE)
    assert url.database.endswith("_test"), "tests drop the database, so its name must end in _test"
    server = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{url.database}"'))
    command.upgrade(Config("alembic.ini"), "head")
    hashed = hash_password(PASSWORD)
    with session_factory()() as db:
        db.add_all(User(email=f"{r}@example.com", name=r, role=r, password_hash=hashed) for r in ("admin", "agent", "viewer"))
        db.commit()


@pytest.fixture
def world(schema):
    """A freshly stocked shop for every test that uses the database."""
    with engine().begin() as c:
        c.execute(text("ALTER TABLE audit_events DISABLE TRIGGER USER"))
        c.execute(text("TRUNCATE conversations, agent_runs, audit_events, sessions, jobs, ledger, delivery_events, order_items, orders, "
                       "products, customers, shop_settings"))
        c.execute(text("ALTER TABLE audit_events ENABLE TRIGGER USER"))
    with session_factory()() as db:
        shop.seed(db, service.now())
        db.commit()


@pytest.fixture
def db(world):
    with session_factory()() as session:
        yield session


@pytest.fixture
def as_role(world):
    def make(role):
        client = TestClient(app, headers={"x-requested-with": "replywell"})
        assert client.post("/api/login", json={"email": f"{role}@example.com", "password": PASSWORD}).status_code == 200
        return client
    return make


@pytest.fixture
def client(as_role):
    return as_role("agent")


class Scripted:
    """Stands in for the AI and proposes exactly what the test says, however bad."""

    name = "scripted"

    def __init__(self, action=None, reply="Hello, thanks for your email. All sorted for you. Fernhollow Goods", **flags):
        self.decision = Decision("Scripted.", action or Action(), reply, **flags)

    def decide(self, email, lookup, policy):
        lookup.list_orders()
        return self.decision, Usage(model="scripted")


@pytest.fixture
def send(client):
    """Send an email, let an agent handle it, and return the conversation."""
    def go(sender, body, agent, subject="Hello"):
        address = shop.email(sender) if sender in shop.CUSTOMERS else sender
        response = client.post("/api/conversations", json={"sender": address, "subject": subject, "body": body})
        assert response.status_code == 201, response.text
        assert worker.process_one(agent)
        return client.get(f"/api/conversations/{response.json()['id']}").json()
    return go
