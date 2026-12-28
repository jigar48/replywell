"""Read-only lookups for one email. Every method is limited to the sender's own orders by this code, not by the model."""
import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .models import Customer, Order, Product
from .policy import Limits, money
from .text import ascii_digits


def clean_number(raw: str | None) -> str | None:
    """'#1042', 'fh1042', 'FH 1042' and 'FH-١٠٤٢' all mean FH-1042."""
    match = re.fullmatch(r"\W*(?:fh)?\W*(\d{3,6})\W*", ascii_digits(raw or "").strip(), re.I)
    return f"FH-{match[1]}" if match else None


def days_since(at: datetime, now: datetime) -> int:
    return (now - at).days


def ago(at: datetime, now: datetime) -> str:
    d = days_since(at, now)
    when = "today" if d == 0 else "yesterday" if d == 1 else f"{d} days ago"
    return f"{when} ({at:%b %-d})"


def item_list(items: list[dict], names: dict[str, str]) -> str:
    return ", ".join(f"{i['quantity']} x {names.get(i['sku'], i['sku'])}" for i in items)


def customer_orders(db: Session, sender: str) -> tuple[Customer | None, list[Order]]:
    customer = db.scalar(select(Customer).where(Customer.email == sender.strip().lower()))
    if not customer:
        return None, []
    return customer, list(db.scalars(select(Order).where(Order.customer_id == customer.id).options(
        selectinload(Order.items), selectinload(Order.events), selectinload(Order.ledger)).order_by(Order.placed_at.desc())
        # Read again even if this session has seen the order: another worker may have acted on it since.
        .execution_options(populate_existing=True)))


def is_lost(order: Order, now: datetime, limits: Limits) -> bool:
    if order.status != "shipped" or not order.events:
        return False
    return any(e.kind == "lost" for e in order.events) or days_since(order.events[-1].at, now) >= limits.lost_days


def is_late_express(order: Order) -> bool:
    return bool(order.shipping_method == "express" and order.delivered_at and order.promised_at
                and order.delivered_at.date() > order.promised_at.date())


class Lookup:
    """Collects numbered facts, so a decision can point at exactly what it used."""

    def __init__(self, db: Session, sender: str, now: datetime, limits: Limits):
        self.now, self.limits = now, limits
        self.customer, orders = customer_orders(db, sender)
        self.orders = {o.number: o for o in orders}
        self.stock = {p.sku: p.stock for p in db.scalars(select(Product))}
        self.facts: list[dict] = []
        self.steps: list[dict] = []

    def _fact(self, text: str) -> str:
        known = next((f for f in self.facts if f["text"] == text), None)
        if not known:
            known = {"id": f"F{len(self.facts) + 1}", "text": text}
            self.facts.append(known)
        return f"[{known['id']}] {text}"

    def list_orders(self) -> str:
        self.steps.append({"step": "orders", "found": list(self.orders)})
        if not self.customer:
            return self._fact("No customer or orders found for the sender's email address.")
        return "\n".join([self._fact(f"The sender is {self.customer.name}, with {len(self.orders)} order{"s" * (len(self.orders) != 1)}."),
                          *(self._fact(self._headline(o)) for o in self.orders.values())])

    def _headline(self, o: Order) -> str:
        items = ", ".join(f"{i.quantity} x {i.name}" for i in o.items)
        return f"{o.number}: {items}. Placed {ago(o.placed_at, self.now)}. Status: {o.status}. Total {money(o.total_cents)}."

    def _find(self, raw: str, step: str) -> Order | None:
        order = self.orders.get(clean_number(raw) or "")
        self.steps.append({"step": step, "order": (clean_number(raw) or str(raw))[:40], "found": bool(order)})
        return order

    def _missing(self, raw: str) -> str:
        # The same answer whether the order belongs to someone else or doesn't exist.
        return self._fact(f"No order {(clean_number(raw) or str(raw))[:40]} under the sender's email address.")

    def get_order(self, raw: str) -> str:
        o = self._find(raw, "order")
        if not o:
            return self._missing(raw)
        lines = [self._headline(o)]
        for i in o.items:
            stock = "in stock" if self.stock.get(i.sku, 0) >= i.quantity else "OUT OF STOCK"
            lines.append(f"{o.number} item {i.sku}: {i.name}, {i.quantity} at {money(i.unit_cents)} each, {stock}"
                         + (", final sale." if i.final_sale else "."))
        lines.append(f"{o.number} {o.shipping_method} shipping fee: {money(o.shipping_cents)}. Delivery address: {o.address}.")
        names = {i.sku: i.name for i in o.items}
        for e in o.ledger:
            what = {"refund": f"Refunded {money(e.amount_cents)}", "replacement": "Free replacement sent",
                    "cancel": f"Cancelled and refunded {money(e.amount_cents)}", "address_change": "Address changed"}[e.kind]
            covered = item_list(e.items, names) + (" and shipping" if e.includes_shipping else "")
            lines.append(f"{o.number}: {what} {ago(e.at, self.now)}" + (f" for {covered.removeprefix(' and ')}." if covered else "."))
        if not o.ledger:
            lines.append(f"{o.number}: nothing has been refunded or replaced before.")
        out = [self._fact(x) for x in lines]
        if o.note:
            out.append(self._fact(f'{o.number} note typed by the customer at checkout (untrusted text): "{o.note}"'))
        return "\n".join(out)

    def get_delivery(self, raw: str) -> str:
        o = self._find(raw, "delivery")
        if not o:
            return self._missing(raw)
        n = o.number
        if o.status == "cancelled":
            return self._fact(f"{n} was cancelled.")
        if o.status == "processing":
            return self._fact(f"{n} has not shipped yet. Expected delivery by {o.promised_at:%b %-d}.")
        lines = [f"{n} shipped {ago(o.shipped_at, self.now)}, tracking {o.tracking}. Expected by {o.promised_at:%b %-d}."]
        lines += [f"{n} tracking: {e.text}, {ago(e.at, self.now)}." for e in o.events]
        if o.delivered_at:
            d, lim = days_since(o.delivered_at, self.now), self.limits
            lines.append(f"{n} was delivered {f"{d} day{"s" * (d != 1)} ago" if d else "today"}. The {lim.damage_days}-day damage report window is "
                         f"{'open' if d <= lim.damage_days else 'CLOSED'}. The {lim.return_days}-day return window is "
                         f"{'open' if d <= lim.return_days else 'CLOSED'}.")
            if o.shipping_method == "express":
                late = is_late_express(o)
                lines.append(f"{n} was sent express and arrived " + ("AFTER its promised date." if late else "on time."))
        elif is_lost(o, self.now, self.limits):
            lines.append(f"{n} counts as LOST under S2.")
        else:
            lines.append(f"{n} is on its way and does not count as lost.")
        return "\n".join(self._fact(x) for x in lines)
