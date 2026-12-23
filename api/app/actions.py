"""What the agent may propose. One action per email."""
from typing import Literal

from pydantic import BaseModel, ConfigDict

Kind = Literal["none", "refund", "replacement", "cancel", "address_change"]
Reason = Literal["damaged", "wrong_item", "missing_item", "lost_parcel", "late_express", "customer_request", "other"]
KIND_LABELS = {"none": "Reply only", "refund": "Refund", "replacement": "Replacement", "cancel": "Cancel order",
               "address_change": "Change address"}
REASON_LABELS = {"damaged": "Damaged or faulty", "wrong_item": "Wrong item", "missing_item": "Missing item", "lost_parcel": "Lost parcel",
                 "late_express": "Late express delivery", "customer_request": "Customer request", "other": "Other"}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ItemQty(_Strict):
    sku: str
    quantity: int


class Action(_Strict):
    kind: Kind = "none"
    order_number: str | None = None
    items: list[ItemQty] = []
    include_shipping: bool = False
    amount_cents: int = 0
    new_address: str | None = None
    reason: Reason = "other"
