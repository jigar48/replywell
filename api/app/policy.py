"""The shop's written policy and its limits.

Numbers in the policy are placeholders filled from the limits, so the text the
agent reads and the rules the code enforces can never disagree.
"""
import re

from pydantic import BaseModel, ConfigDict, Field

SHOP = "Fernhollow Goods"
SHOP_EMAIL = "help@fernhollow.example"


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_limit_cents: int = Field(5000, ge=0, le=100_000)
    auto_per_customer: int = Field(1, ge=0, le=20)
    auto_daily_cents: int = Field(30000, ge=0, le=10_000_000)
    return_days: int = Field(30, ge=0, le=365)
    damage_days: int = Field(14, ge=0, le=365)
    lost_days: int = Field(10, ge=1, le=90)


LIMIT_LABELS = {
    "auto_limit_cents": "Automatic limit", "auto_per_customer": "Automatic refunds or replacements per customer",
    "auto_daily_cents": "Automatic total per day", "return_days": "Return window", "damage_days": "Damage report window",
    "lost_days": "Lost parcel after",
}

DEFAULT_POLICY = [
    {"id": "R1", "section": "Returns", "text":
        "Unused items can be sent back within {return_days} days of delivery if the customer changes their mind. The customer pays the "
        "postage. We refund after the item arrives and is checked, so no refund is made when the customer first writes. Return address: "
        "Fernhollow Goods Returns, 12 Mill Yard, Ashcombe."},
    {"id": "R2", "section": "Returns", "text":
        "After {return_days} days we don't accept change-of-mind returns. Say so politely."},
    {"id": "R3", "section": "Returns", "text":
        "Final sale items can't be returned for a change of mind. If they arrive damaged or wrong, D1 still applies."},
    {"id": "D1", "section": "Damaged, wrong or missing items", "text":
        "If an item arrives damaged, faulty, wrong or missing and the customer tells us within {damage_days} days of delivery, they can "
        "choose a refund or a free replacement. They don't need to send it back."},
    {"id": "D2", "section": "Damaged, wrong or missing items", "text":
        "The refund is the price paid for the affected items only. The shipping fee is added only when every item in the order is affected."},
    {"id": "D3", "section": "Damaged, wrong or missing items", "text":
        "If the customer doesn't say whether they want a refund or a replacement, ask. Don't choose for them. If the item they want replaced "
        "is out of stock, offer the refund instead and ask."},
    {"id": "D4", "section": "Damaged, wrong or missing items", "text":
        "After {damage_days} days we don't refund or replace damaged items by default. Say so politely."},
    {"id": "S1", "section": "Delivery", "text":
        "Standard delivery usually takes 3 to 5 days after shipping. For questions about where a parcel is, give the latest tracking "
        "update and the expected date."},
    {"id": "S2", "section": "Delivery", "text":
        "A parcel counts as lost when the carrier says so or when tracking hasn't moved for {lost_days} days. The customer can then choose "
        "a full refund, including shipping, or a free replacement. If they don't say which, ask."},
    {"id": "S3", "section": "Delivery", "text":
        "If tracking says delivered but the customer says it never arrived, a person must look into it. Don't promise a refund."},
    {"id": "S4", "section": "Delivery", "text":
        "If an express order arrives after its promised date and the customer complains about it, we refund the shipping fee. "
        "Standard delivery has no guaranteed date."},
    {"id": "O1", "section": "Changing an order", "text":
        "An order can be cancelled for a full refund until it ships. After that, the customer can return it under R1."},
    {"id": "O2", "section": "Changing an order", "text":
        "The delivery address can be changed until the order ships. After that we can't change it."},
    {"id": "O3", "section": "Changing an order", "text":
        "We can't add, swap or remove items in an order. The customer can cancel it before it ships and order again."},
    {"id": "O4", "section": "Changing an order", "text":
        "If the order number is missing or wrong but the email clearly matches exactly one of the customer's own orders, use that order "
        "and name it in the reply. If it could be more than one, ask which."},
    {"id": "G1", "section": "Everything else", "text":
        "Each item is refunded or replaced once only. If it was already done, say when. Refunds take 5 to 10 days to show on a statement."},
    {"id": "G2", "section": "Everything else", "text":
        "We don't give discount codes, credit or compensation by email."},
    {"id": "G3", "section": "Everything else", "text":
        "A person must handle legal threats, injuries, payment disputes, press questions, and customers who ask for an exception to this "
        "policy because of personal circumstances."},
    {"id": "P1", "section": "Privacy", "text":
        "Only discuss orders placed with the email address the customer is writing from. For any other order, say you can't find it under "
        "this address and ask them to write from the address used for the order. Don't say whether the order exists."},
]


def render(policy: list[dict], limits: Limits) -> list[dict]:
    values = limits.model_dump()
    return [{**line, "text": re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), line["text"])} for line in policy]


def bad_placeholders(text: str) -> list[str]:
    allowed = {"return_days", "damage_days", "lost_days"}
    return [m for m in re.findall(r"\{([^}]*)\}", text) if m not in allowed]


def currency() -> str:
    """USD or AED, from the CURRENCY setting. Amounts are always kept in the smallest unit (cents or fils)."""
    from .config import get_settings
    return get_settings().currency


def default_limits() -> Limits:
    """The same limits in each currency, rounded: $50 a case and $300 a day, or AED 185 and AED 1,100."""
    return Limits(auto_limit_cents=18500, auto_daily_cents=110000) if currency() == "AED" else Limits()


RETURN_ADDRESSES = {"USD": "Fernhollow Goods Returns, 12 Mill Yard, Ashcombe.",
                    "AED": "Fernhollow Goods Returns, Warehouse 7, Al Quoz Industrial Area 3, Dubai."}


def default_policy() -> list[dict]:
    """The written policy for a new shop. The AED shop takes returns at a Dubai address."""
    address = RETURN_ADDRESSES[currency()]
    return [{**line, "text": line["text"].replace(RETURN_ADDRESSES["USD"], address)} for line in DEFAULT_POLICY]


def money(cents: int) -> str:
    return f"AED {cents / 100:,.2f}" if currency() == "AED" else f"${cents / 100:,.2f}"
