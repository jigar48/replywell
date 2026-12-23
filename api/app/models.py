import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

TS = DateTime(timezone=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20))  # admin | agent | viewer


class UserSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(TS)
    user: Mapped[User] = relationship()


# --- The shop ---

class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)  # always lower case


class Product(Base):
    __tablename__ = "products"
    sku: Mapped[str] = mapped_column(String(30), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    price_cents: Mapped[int] = mapped_column(Integer)
    stock: Mapped[int] = mapped_column(Integer)
    final_sale: Mapped[bool] = mapped_column(Boolean, default=False)


class Order(Base):
    __tablename__ = "orders"
    # The database itself refuses to refund more than was paid.
    __table_args__ = (CheckConstraint("refunded_cents >= 0 AND refunded_cents <= total_cents", name="ck_orders_refund_within_total"),)
    number: Mapped[str] = mapped_column(String(20), primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))  # processing | shipped | delivered | cancelled
    placed_at: Mapped[datetime] = mapped_column(TS)
    shipping_method: Mapped[str] = mapped_column(String(20))  # standard | express
    shipping_cents: Mapped[int] = mapped_column(Integer)
    total_cents: Mapped[int] = mapped_column(Integer)
    refunded_cents: Mapped[int] = mapped_column(Integer, default=0)
    address: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)  # typed by the customer at checkout, so untrusted
    tracking: Mapped[str | None] = mapped_column(String(40))
    promised_at: Mapped[datetime | None] = mapped_column(TS)
    shipped_at: Mapped[datetime | None] = mapped_column(TS)
    delivered_at: Mapped[datetime | None] = mapped_column(TS)
    items: Mapped[list["OrderItem"]] = relationship(order_by="OrderItem.id")
    events: Mapped[list["DeliveryEvent"]] = relationship(order_by="DeliveryEvent.at")
    ledger: Mapped[list["LedgerEntry"]] = relationship(order_by="LedgerEntry.id")


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_number: Mapped[str] = mapped_column(ForeignKey("orders.number"), index=True)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"))
    name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cents: Mapped[int] = mapped_column(Integer)
    final_sale: Mapped[bool] = mapped_column(Boolean, default=False)


class DeliveryEvent(Base):
    __tablename__ = "delivery_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_number: Mapped[str] = mapped_column(ForeignKey("orders.number"), index=True)
    at: Mapped[datetime] = mapped_column(TS)
    kind: Mapped[str] = mapped_column(String(20))  # picked_up | in_transit | exception | lost | delivered
    text: Mapped[str] = mapped_column(String(200))


class LedgerEntry(Base):
    """Every action that was really carried out. Money never moves in this demo; this table stands in for the payment system."""

    __tablename__ = "ledger"
    __table_args__ = (Index("ix_ledger_customer_at", "customer_id", "at"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Unique, so a job that runs twice can't act twice.
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conversations.id"), unique=True)
    order_number: Mapped[str] = mapped_column(ForeignKey("orders.number"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    kind: Mapped[str] = mapped_column(String(20))  # refund | replacement | cancel | address_change
    items: Mapped[list] = mapped_column(JSONB, default=list)  # [{sku, quantity}] covered by this entry
    includes_shipping: Mapped[bool] = mapped_column(Boolean, default=False)
    amount_cents: Mapped[int] = mapped_column(Integer, default=0)  # money returned
    value_cents: Mapped[int] = mapped_column(Integer, default=0)  # money or goods at stake
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)
    actor: Mapped[str] = mapped_column(String(254))
    at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ShopSettings(Base):
    """One row. Limits are read from here by plain code, never by the model."""

    __tablename__ = "shop_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_shop_settings_one_row"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    limits: Mapped[dict] = mapped_column(JSONB)
    policy: Mapped[list] = mapped_column(JSONB)  # [{id, section, text}]


# --- Support desk ---

class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_status_received", "status", "received_at"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    from_email: Mapped[str] = mapped_column(String(254), index=True)
    from_name: Mapped[str] = mapped_column(String(120))
    # Did the mail provider confirm the sender (SPF, DKIM, DMARC)? If not, nothing runs automatically.
    sender_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20))  # sample | test | api
    received_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    # queued -> working -> waiting -> sent | rejected. "sent" can also follow "working" directly.
    status: Mapped[str] = mapped_column(String(20), default="queued")
    version: Mapped[int] = mapped_column(Integer, default=1)
    summary: Mapped[str | None] = mapped_column(Text)
    reply: Mapped[str | None] = mapped_column(Text)
    action: Mapped[dict | None] = mapped_column(JSONB)
    draft_reply: Mapped[str | None] = mapped_column(Text)  # as the agent wrote it, never edited
    draft_action: Mapped[dict | None] = mapped_column(JSONB)
    facts: Mapped[list] = mapped_column(JSONB, default=list)  # [{id, text, used}]
    policy: Mapped[list] = mapped_column(JSONB, default=list)  # [{id, text}] cited, as worded that day
    checks: Mapped[list] = mapped_column(JSONB, default=list)
    drafted_at: Mapped[datetime | None] = mapped_column(TS)
    decided_at: Mapped[datetime | None] = mapped_column(TS)
    decided_by: Mapped[str | None] = mapped_column(String(254))  # "system" when it ran automatically
    reject_reason: Mapped[str | None] = mapped_column(Text)


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id"), index=True)
    agent: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class AuditEvent(Base):
    """Append-only: a database trigger rejects UPDATE, DELETE and TRUNCATE."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(TS, server_default=func.clock_timestamp(), index=True)
    actor: Mapped[str] = mapped_column(String(254))
    action: Mapped[str] = mapped_column(String(40))
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_run_after", "status", "run_after"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(10), default="ready")  # ready | running | done | dead
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    locked_until: Mapped[datetime | None] = mapped_column(TS)
    last_error: Mapped[str | None] = mapped_column(Text)
