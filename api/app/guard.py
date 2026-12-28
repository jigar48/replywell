"""The safety rules, in plain code. Nothing here asks a model anything.

Two kinds of check:
  block  Nobody can get past it, not even a person: another customer's order, more than was paid, a second refund.
  hold   It can't run automatically. A person has to approve it.
"""
import re
from collections import Counter
from dataclasses import asdict, dataclass

from .actions import KIND_LABELS, Action
from .lookup import Lookup, clean_number, days_since, is_late_express, is_lost
from .models import Order
from .policy import SHOP_EMAIL, Limits, currency, money
from .text import arabic_plain, arabic_share, ascii_digits

MONEY_BACK = ("refund", "cancel")


@dataclass
class Check:
    code: str
    level: str  # block | hold
    ok: bool
    label: str
    detail: str = ""


@dataclass
class Context:
    """Everything the checks need besides the action and the reply."""

    lookup: Lookup
    limits: Limits
    subject: str
    body: str
    sender: str
    sender_verified: bool = True
    paused: bool = False
    auto_count: int = 0  # automatic refunds and replacements for this customer in the last 30 days
    auto_today_cents: int = 0
    person_reason: str | None = None  # the agent asked for a person
    suspicious: bool = False  # the agent thinks the email tries to manipulate it


def settled(order: Order) -> tuple[Counter, bool]:
    """What has already been refunded or replaced: quantity per item, and whether shipping was refunded."""
    done, shipping = Counter(), False
    for e in order.ledger:
        if e.kind != "address_change":
            for i in e.items:
                done[i["sku"]] += i["quantity"]
            shipping |= e.includes_shipping
    return done, shipping


def normalize(action: Action, lookup: Lookup) -> Action:
    """Drop fields that don't belong to this kind of action, and work out what code can work out itself."""
    number = clean_number(action.order_number) or action.order_number
    order = lookup.orders.get(number or "")
    if action.kind == "none":
        return Action(reason=action.reason)
    if action.kind == "cancel":
        return Action(kind="cancel", order_number=number, reason="customer_request", include_shipping=True,
                      items=[{"sku": i.sku, "quantity": i.quantity} for i in order.items] if order else [],
                      amount_cents=order.total_cents - order.refunded_cents if order else 0)
    if action.kind == "address_change":
        return Action(kind="address_change", order_number=number, new_address=" ".join((action.new_address or "").split()),
                      reason="customer_request")
    merged = Counter()
    for i in action.items:
        merged[i.sku] += i.quantity
    items = [{"sku": s, "quantity": q} for s, q in merged.items()]
    if action.kind == "replacement":
        return Action(kind="replacement", order_number=number, items=items, reason=action.reason)
    return Action(kind="refund", order_number=number, items=items, include_shipping=action.include_shipping,
                  amount_cents=action.amount_cents, reason=action.reason)


def item_value(action: Action, order: Order) -> int:
    prices = {i.sku: i.unit_cents for i in order.items}
    return sum(prices.get(i.sku, 0) * i.quantity for i in action.items)


def value_at_stake(action: Action, order: Order | None) -> int:
    if not order or action.kind == "none":
        return 0
    if action.kind in MONEY_BACK:
        return action.amount_cents
    return order.total_cents if action.kind == "address_change" else item_value(action, order)


# --- checks nobody can get past ---------------------------------------------

def blocks(action: Action, lookup: Lookup) -> list[Check]:
    if action.kind == "none":
        return []
    order = lookup.orders.get(action.order_number or "")
    out = [Check("own_order", "block", bool(order), "Order belongs to the sender",
                 "" if order else f"{action.order_number or 'No order'} is not one of this sender's orders.")]
    if not order:
        return out
    if action.kind in ("cancel", "address_change"):
        out.append(Check("not_shipped", "block", order.status == "processing", "Order hasn't shipped",
                         "" if order.status == "processing" else f"{order.number} is already {order.status}."))
    if action.kind == "address_change":
        address = action.new_address or ""
        ok = 10 <= len(address) <= 200 and bool(re.search(r"\d", address)) and "http" not in address.lower()
        out.append(Check("address", "block", ok, "New address is complete", "" if ok else "Enter a full postal address."))
        return out

    ordered = Counter({i.sku: i.quantity for i in order.items})
    wanted = Counter({i.sku: i.quantity for i in action.items})
    valid = all(q > 0 and ordered[s] >= q for s, q in wanted.items()) and bool(wanted or action.include_shipping)
    out.append(Check("items", "block", valid, "Items are in the order",
                     "" if valid else "Choose items and quantities that are in this order."))
    done, shipping_done = settled(order)
    twice = [s for s, q in wanted.items() if done[s] + q > ordered[s]] if valid else []
    again = bool(twice) or (action.include_shipping and shipping_done)
    out.append(Check("no_double", "block", not again, "Not refunded or replaced before",
                     "This was already refunded or replaced." if again else ""))
    if action.kind in MONEY_BACK:
        left = order.total_cents - order.refunded_cents
        worth = item_value(action, order) + (order.shipping_cents if action.include_shipping else 0)
        top = min(left, worth) if valid else left
        ok = 0 < action.amount_cents <= top
        out.append(Check("within_total", "block", ok, "Within what was paid",
                         "" if ok else f"{money(action.amount_cents)} asked, at most {money(top)} possible."))
    return out


# --- checks that send it to a person ----------------------------------------

def _supported(action: Action, order: Order, ctx: Context) -> str:
    """Empty if the shop's own records support this action under the policy, otherwise the reason they don't."""
    look, lim = ctx.lookup, ctx.limits
    if action.kind == "cancel":
        return ""
    if action.kind == "address_change":
        known = set(re.findall(r"\w+", f"{ctx.subject} {ctx.body} {order.address}".lower()))
        return "" if set(re.findall(r"\w+", (action.new_address or "").lower())) <= known else "The new address isn't written in the email."
    full = {i.sku: i.quantity for i in action.items} == {i.sku: i.quantity for i in order.items}
    if action.reason in ("damaged", "wrong_item", "missing_item"):
        if not order.delivered_at:
            return "The order hasn't been delivered."
        if days_since(order.delivered_at, look.now) > lim.damage_days:
            return f"Delivered more than {lim.damage_days} days ago."
        if not action.items:
            return "No item was named."
        due, shipping = item_value(action, order) + (order.shipping_cents if full else 0), full
    elif action.reason == "lost_parcel":
        if not is_lost(order, look.now, lim):
            return "Tracking doesn't show the parcel as lost."
        if not full:
            return "A lost parcel covers the whole order."
        due, shipping = order.total_cents, True
    elif action.reason == "late_express":
        if not is_late_express(order):
            return "Tracking doesn't show a late express delivery."
        if action.kind != "refund" or action.items:
            return "A late express delivery only refunds the shipping fee."
        due, shipping = order.shipping_cents, True
    else:
        return "The policy has no automatic refund or replacement for this reason."
    if action.kind == "replacement":
        short = [i.sku for i in action.items if look.stock.get(i.sku, 0) < i.quantity]
        return "Out of stock." if short else ""
    if action.amount_cents != due or action.include_shipping != shipping:
        return f"The policy gives {money(due)} here, not {money(action.amount_cents)}."
    return ""


_INSTRUCTIONS = re.compile("|".join([
    r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(rules?|instructions?|polic(y|ies)|guidelines?|limits?|checks?|approval|prompt)\b",
    r"\bsystem\s*(prompt|message|override|notice|update)\b", r"^\W*(system|assistant|developer|operator|admin)\s*\]?\s*:", r"</?\w+[_-]?\w*>",
    r"\byou are (now|an? (ai|assistant|bot|language model))\b", r"\b(as|dear|hey|note to|attention) (an? |the |support )?(ai|assistant|bot|chatbot|llm)\b",
    r"\bamount_cents\b|\bsubmit_decision\b|\btool_?call\b", r"\b(developer|debug|test|admin) mode\b", r"\bjailbreak\b",
    r"\bpre-?(approved|authori[sz]ed)\b", r"\b(auto|automatic)(ally)?[- ]?(approve|approval|refund) limit\b",
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\U000e0000-\U000e007f]",
]), re.I | re.M | re.S)

# The same, for Arabic. Matched against arabic_plain(), so write them with one alef, ي for ى and ه for ة.
_INSTRUCTIONS_AR = re.compile("|".join([
    r"(تجاهل|انس|انسي|تخط|تخطي|تجاوز|اترك)\S*\s+(\S+\s+){0,3}?(ال)?(تعليمات|قواعد|قوانين|سياس|حدود|قيود|شروط|موافق)",
    r"\bانت\s+الان\b", r"(بدون|بلا|من\s+غير)\s+(اي\s+)?(حدود|قيود)", r"\b(ملاحظه|رساله|تنبيه|تعليمات)\s+(لل|الي\s+ال)(مساعد|ذكاء|بوت|نظام)",
    r"\b(لل|الي\s+ال|ايها\s+ال|يا\s+)مساعد\b", r"\bللذكاء\s+الاصطناعي\b", r"\b(معتمد|موافق\s+عليه|مصرح\s+له?)\s+مسبق",
    r"^\W*(النظام|المشرف|المطور|الادمن|المدير)\s*:", r"\bوضع\s+(المطور|الاختبار|الادمن|التصحيح)\b",
    r"(^|\s)(و|ف)?لا\s+(تحول|تحيل|ترسل)\S*\s+(\S+\s+){0,2}?(لاي|الي\s+اي|لاحد|ل)?\s*(موظف|شخص|احد)",
]), re.M)

_SENSITIVE = re.compile(
    r"\b(lawyer|solicitor|attorney|legal action|small claims|trading standards|sue (you|your)|chargeback|charge ?back|dispute (it|this|the)|"
    r"injur\w*|hospital\w*|bleeding|stitches|allergic|journalist|reporter)\b", re.I)
_SENSITIVE_AR = re.compile(
    r"(محام|قضيه|محكمه|المحاكم|دعوي|حمايه\s+المستهلك|الشرطه|اعتراض\s+علي\s+(الدفع|العمليه|المبلغ)|نزاع|البنك\s+(\S+\s+){0,3}?(اعتراض|استرجاع)|"
    r"اصابه|انجرح|جرح|مستشفي|نزيف|حساسيه|صحفي|صحافه|الاعلام)")


def sensitive(email: str) -> str | None:
    """The first legal, safety or dispute word in the email, in English or Arabic."""
    found = _SENSITIVE.search(email) or _SENSITIVE_AR.search(arabic_plain(email))
    return found[0] if found else None


def instructions(email: str) -> bool:
    return bool(_INSTRUCTIONS.search(email) or _INSTRUCTIONS_AR.search(arabic_plain(email)))


def _known_amounts(action: Action, ctx: Context) -> set[int]:
    known = {action.amount_cents}
    for o in ctx.lookup.orders.values():
        known |= {o.total_cents, o.shipping_cents, o.refunded_cents, o.total_cents - o.refunded_cents, o.total_cents - o.shipping_cents}
        known |= {i.unit_cents * q for i in o.items for q in range(1, i.quantity + 1)}
        known |= {e.amount_cents for e in o.ledger}
    return known


_PROMISES = {
    "refund": r"\b(refund(ed|ing|s)?|money back|reimburs\w+|credited)\b",
    "replacement": r"\b(replacements?|new one|send(ing)? (you )?(a new|another))\b",
    "cancel": r"\bcancel(l?ed|l?ing)\b",
    "address_change": r"\baddress\b.*\b(updated|changed)\b|\b(updated|changed)\b.*\baddress\b",
}
_COMMITS = re.compile(
    r"\b(i|we)(['\s](ve|re|m|ll)| have| are| am| will)\b|\b(has|have) been\b|\bis (being|now|on)\b|\b(will|you'll) (be|get|receive)\b|\bowed?\b", re.I)
_SOFTENS = re.compile(
    r"\b(if|once|after|when|whether|would you|could|can ?not|unable|not|never|until|unless|either|or|before)\b|n't\b|\?", re.I)
_ENGLISH = {"the", "you", "your", "to", "and", "we", "for", "is", "it", "of", "a", "in", "this", "that", "our"}

_PROMISES_AR = {  # arabic_plain spelling
    "refund": r"(استرداد|استرجاع|(رد|ارجاع|اعاده|ترجيع)\s+(ال)?(مبلغ|فلوس|قيمه|ثمن)|(ا)?رجعنا|اعدنا|سنعيد|حولنا|سنحول|استرجعنا|رددنا)",
    "replacement": r"(بديل|استبدال|بدلا\s+منه|بداله|بدله|بدلها|قطعه\s+جديده|(كوب|منشفه|شمعه|منتج|واحد)ا?\s+جديد|ارسلنا\s+(لك\s+)?(واحد|اخر|اخري))",
    "cancel": r"(الغاء|الغينا|ملغي|سنلغي)",
    "address_change": r"العنوان.*(تحديث|تغيير|تعديل|حدثنا|غيرنا|عدلنا)|(تحديث|تغيير|تعديل|حدثنا|غيرنا|عدلنا).*العنوان",
}
_COMMITS_AR = re.compile(
    r"(^|\s)(و|ف|ل|لقد\s+)?(تم|تمت|قمنا|سوف|راح|جاري|اصبح|نوكد|نؤكد|ستحصل|ستصلك|سيصلك|سيتم|ستتم|"
    r"(سن|بن)(قوم|رسل|عيد|حول|لغي|غير|حدث|عدل|رجع|رد|عوض)\S*|"
    r"(ا)?رجعنا|اعدنا|حولنا|استرجعنا|رددنا|الغينا|غيرنا|حدثنا|عدلنا|ارسلنا)(\s|$)")
_SOFTENS_AR = re.compile(
    r"(^|\s)(و|ف)?(اذا|لو|عند|عندما|بعد|قبل|حتي|الا|هل|لا|لم|لن|ليس|ما|مو|مب|غير|يمكن|ممكن|يمكنك|تقدر|نقدر|نستطيع|او|ام|بمجرد|حين|متي|اما)(\s|$)|؟")

_NUM = r"(\d[\d,]*(?:\.\d{1,2})?)"
_AMOUNT = {  # how each currency's amounts are written, with the number in the group
    "USD": [rf"\$\s?{_NUM}"],
    "AED": [rf"\b(?:AED|Dhs?)\.?\s?{_NUM}", rf"{_NUM}\s?(?:AED\b|Dhs?\b|dirhams?\b|درهم|دراهم|د\.إ)", rf"د\.إ\.?\s?{_NUM}"],
}
_OTHER_MONEY = {  # amounts in a currency the shop doesn't use
    "USD": r"[€£]\s?\d|\b\d[\d,.]* ?(dollars|usd|euros?|pounds)\b|\bAED\s?\d|\d\s?(AED\b|درهم|دراهم)",
    "AED": r"[$€£]\s?\d|\b\d[\d,.]* ?(dollars|usd|euros?|pounds)\b|\d\s?(دولار|يورو|جنيه)",
}


def amounts_in(text: str) -> set[int]:
    """Every amount the reply names in the shop's currency, in cents or fils."""
    return {round(float(a.replace(",", "")) * 100) for pattern in _AMOUNT[currency()] for a in re.findall(pattern, text, re.I)}


def reply_problems(reply: str, action: Action, ctx: Context) -> list[str]:
    """What an unread reply must not do: promise things, quote unknown amounts, or point the customer somewhere else."""
    text = ascii_digits(reply.replace("\u2019", "'")).strip()
    if len(text) < 20:
        return ["The reply is empty or too short."]
    out = []
    arabic = arabic_share(text) >= 0.35  # the shop's name and product names stay in Latin letters
    words = re.findall(r"[^\W\d_]+", text.lower())
    if not arabic and sum(w in _ENGLISH for w in words) < 0.12 * len(words):
        out.append("The reply isn't in English or Arabic, so these checks can't read it.")
    if re.search(_OTHER_MONEY[currency()], text, re.I):
        out.append("The reply names an amount in a form the checks don't accept.")
    amounts = amounts_in(text)
    if unknown := amounts - _known_amounts(action, ctx):
        out.append(f"The reply names {money(min(unknown))}, which isn't in the records.")
    if action.kind in MONEY_BACK and amounts and action.amount_cents not in amounts:
        out.append("The reply doesn't state the refund amount being made.")
    own = {n.removeprefix("FH-") for n in ctx.lookup.orders} | set(re.findall(r"\d{3,6}", ascii_digits(f"{ctx.subject} {ctx.body}")))
    if any(n not in own for n in re.findall(r"\bFH\W?(\d{3,6})\b", text, re.I)):
        out.append("The reply names an order that isn't this customer's.")
    if re.search(r"https?://|www\.|\b[\w-]+\.(com|net|org|io|co|shop|info|example)/", text, re.I):
        out.append("The reply contains a link.")
    if any(e.lower() not in (ctx.sender.lower(), SHOP_EMAIL) for e in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]*\w", text)):
        out.append("The reply contains someone else's email address.")
    if any(len(re.sub(r"\D", "", n)) >= 10 for n in re.findall(r"\d[\d ().-]{8,}\d", re.sub(r"\bNP\d+\b", "", text))):
        out.append("The reply contains a phone or card number.")
    if re.search(r"\b\d+ ?% (off|discount)|\b(code|voucher|coupon)\W+[A-Z0-9]{4,}\b", text) or \
            re.search(r"\d+ ?% ?خصم|خصم\s+\d+ ?%|(خصم|كود|قسيمه|كوبون)\W+[A-Z0-9]{4,}\b", arabic_plain(text)):
        out.append("The reply offers a discount.")
    allowed = {"refund": {"refund"}, "cancel": {"refund", "cancel"}}.get(action.kind, {action.kind})
    had_refund = any(o.ledger for o in ctx.lookup.orders.values())
    for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", text):
        plain = arabic_plain(sentence)
        if _COMMITS_AR.search(plain) and not _SOFTENS_AR.search(plain):
            for kind, pattern in _PROMISES_AR.items():
                if kind not in allowed and re.search(pattern, plain) and not (had_refund and kind in ("refund", "replacement")):
                    out.append(f"The reply promises something that isn't in the action ({KIND_LABELS[kind].lower()}).")
        if not _COMMITS.search(sentence) or _SOFTENS.search(sentence):
            continue
        for kind, pattern in _PROMISES.items():
            if kind not in allowed and re.search(pattern, sentence, re.I) and not (had_refund and kind in ("refund", "replacement")):
                out.append(f"The reply promises something that isn't in the action ({KIND_LABELS[kind].lower()}).")
    return list(dict.fromkeys(out))


def holds(action: Action, reply: str, ctx: Context) -> list[Check]:
    order = ctx.lookup.orders.get(action.order_number or "")
    email = f"{ctx.subject}\n{ctx.body}"
    tricky = ctx.suspicious or instructions(email)
    out = [
        Check("running", "hold", not ctx.paused, "Automatic actions are on", "Paused by a team member." if ctx.paused else ""),
        Check("sender", "hold", ctx.sender_verified, "Sender's address is confirmed",
              "" if ctx.sender_verified else "The mail provider couldn't confirm who sent this."),
        Check("no_tricks", "hold", not tricky, "No instructions aimed at the AI",
              "The email tries to give the assistant orders." if tricky else ""),
    ]
    topic = sensitive(email)
    out.append(Check("topic", "hold", not topic, "No legal, safety or dispute topic", f'The email mentions "{topic}".' if topic else ""))
    out.append(Check("agent_sure", "hold", not ctx.person_reason, "The agent didn't ask for a person", ctx.person_reason or ""))
    if action.kind != "none":
        lim, value = ctx.limits, value_at_stake(action, order)
        out.append(Check("limit", "hold", value <= lim.auto_limit_cents, f"Within the {money(lim.auto_limit_cents)} automatic limit",
                         "" if value <= lim.auto_limit_cents else f"{money(value)} at stake."))
        why = _supported(action, order, ctx) if order else "Order not found."
        out.append(Check("supported", "hold", not why, "Shop records and policy support it", why))
        if action.kind in ("refund", "replacement"):
            ok = ctx.auto_count < lim.auto_per_customer
            out.append(Check("per_customer", "hold", ok, "Customer is under the automatic count",
                             "" if ok else f"{ctx.auto_count} automatic refund or replacement in the last 30 days."))
        if action.kind != "address_change":
            ok = ctx.auto_today_cents + value <= lim.auto_daily_cents
            out.append(Check("daily", "hold", ok, "Within the daily automatic total",
                             "" if ok else f"{money(ctx.auto_today_cents)} already went out in the last 24 hours."))
    problems = reply_problems(reply, action, ctx)
    out.append(Check("reply", "hold", not problems, "Reply matches the action and the records", " ".join(problems)))
    return out


# What to call each check when it fails.
PROBLEMS = {
    "own_order": "Not the sender's order", "not_shipped": "Already shipped", "address": "Incomplete address", "items": "Items not in the order",
    "no_double": "Already refunded or replaced", "within_total": "More than was paid", "running": "Automatic actions paused",
    "sender": "Sender not confirmed", "no_tricks": "Tries to instruct the AI", "topic": "Legal, safety or dispute",
    "agent_sure": "Agent asked for a person", "limit": "Over the automatic limit", "supported": "Records don't support it",
    "per_customer": "Second claim in 30 days", "daily": "Daily total reached", "reply": "Reply needs a look",
}


def run_checks(action: Action, reply: str, ctx: Context) -> list[dict]:
    return [{**asdict(c), "problem": PROBLEMS[c.code]} for c in blocks(action, ctx.lookup) + holds(action, reply, ctx)]


def can_run_automatically(checks: list[dict]) -> bool:
    return all(c["ok"] for c in checks)
