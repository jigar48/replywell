export type Currency = "USD" | "AED";
export type User = {
  email: string; name: string; role: "admin" | "agent" | "viewer"; demo: boolean; agent: string; currency: Currency; paused: boolean;
};
export type Kind = "none" | "refund" | "replacement" | "cancel" | "address_change";
export type Action = {
  kind: Kind; order_number: string | null; items: { sku: string; quantity: number }[]; include_shipping: boolean;
  amount_cents: number; new_address: string | null; reason: string;
};
export type Check = { code: string; level: "block" | "hold"; ok: boolean; label: string; problem: string; detail: string };
export type Summary = {
  id: string; from_name: string; from_email: string; subject: string; status: "queued" | "working" | "waiting" | "sent" | "rejected";
  summary: string | null; received_at: string; decided_at: string | null; decided_by: string | null;
  kind: Kind | null; kind_label: string | null; amount_cents: number; why_waiting: string | null; tricky: boolean;
};
export type Order = {
  number: string; status: string; placed_at: string; delivered_at: string | null; promised_at: string | null; address: string;
  shipping_method: string; shipping_cents: number; shipping_refunded: boolean; total_cents: number; refunded_cents: number;
  note: string | null; tracking: string | null; latest: { at: string; text: string } | null;
  items: { sku: string; name: string; quantity: number; unit_cents: number; settled: number }[];
};
export type Detail = Summary & {
  version: number; body: string; sender_verified: boolean; reply: string | null; action: Action | null; edited: boolean;
  facts: { id: string; text: string; used: boolean }[]; policy: { id: string; text: string }[]; checks: Check[];
  reject_reason: string | null; orders: Order[]; kinds: Record<Kind, string>; reasons: Record<string, string>;
};
export type AuditEvent = {
  id: number; at: string; actor: string; action: string; conversation_id: string | null; detail: Record<string, unknown>;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { "x-requested-with": "replywell", ...(body ? { "content-type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  if (res.ok) return res.json();
  if (res.status === 401 && path !== "/login") window.location.assign("/login");
  const detail = await res.json().then((j) => j.detail).catch(() => null);
  throw new ApiError(res.status, typeof detail === "string" ? detail : "Something went wrong. Check what you entered and try again.");
}

export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");
// The shop's currency comes from the API (/me), which the desk layout reads before any page shows an amount.
let shopCurrency: Currency = "USD";
export const setCurrency = (c: Currency) => { shopCurrency = c; };
export const money = (cents: number) => (cents / 100).toLocaleString("en-US", { style: "currency", currency: shopCurrency });
/** What goes before an amount typed in a form: "$" or "AED". */
export const currencyUnit = () => (shopCurrency === "USD" ? "$" : shopCurrency);
/** The currency's name in a label, like "Amount in dollars". */
export const currencyName = () => (shopCurrency === "USD" ? "dollars" : "dirhams");
export const when = (iso: string) =>
  new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
export const day = (iso: string) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
export const person = (actor: string) => (actor === "system" ? "Replywell" : actor);

export function ago(iso: string) {
  const min = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  return min < 1 ? "now" : min < 60 ? `${min} min` : min < 1440 ? `${Math.floor(min / 60)} h` : `${Math.floor(min / 1440)} d`;
}

const ACTIONS: Record<string, string> = {
  "email.received": "Email received", "lookup.orders": "Looked up customer", "lookup.order": "Looked up order",
  "lookup.delivery": "Looked up delivery", "agent.proposed": "Drafted a reply", "agent.failed": "Couldn't draft",
  "checks.finished": "Ran the checks", "action.refund": "Refunded", "action.replacement": "Sent a replacement",
  "action.cancel": "Cancelled order", "action.address_change": "Changed address", "reply.sent": "Reply sent",
  "draft.edited": "Edited the draft", "draft.approved": "Approved", "draft.rejected": "Rejected", "draft.requested": "Asked for a new draft",
  "conversation.viewed": "Viewed", "automation.paused": "Paused automatic actions", "automation.resumed": "Resumed automatic actions",
  "settings.changed": "Changed settings", "demo.seeded": "Demo shop created", login: "Signed in", "login.failed": "Failed sign-in",
  "user.created": "User created",
};
export const actionLabel = (a: string) => ACTIONS[a] ?? a;

export function eventDetail({ action, detail }: AuditEvent): string {
  const d = detail as Record<string, never>;
  const list = (x: unknown) => (Array.isArray(x) ? x.join(", ") : "");
  if (action === "email.received") return String(d.subject);
  if (action === "lookup.orders") return list(d.found) || "No orders under this address";
  if (action === "lookup.order" || action === "lookup.delivery") return `${d.order}${d.found ? "" : ": not under this address"}`;
  if (action === "agent.proposed") {
    const a = d.action as Action;
    const what = a.kind === "none" ? "reply only" : `${a.kind.replace("_", " ")} ${a.order_number}${a.amount_cents ? ` ${money(a.amount_cents)}` : ""}`;
    return `${what}${d.model ? `, ${d.model}` : ", no AI"}`;
  }
  if (action === "checks.finished") return list(d.stopped_by) ? `Held: ${list(d.stopped_by)}` : `All ${d.passed} passed`;
  if (action === "action.address_change") return `${d.order}: ${d.after}`;
  if (action.startsWith("action.")) return `${d.order}${d.amount_cents ? ` ${money(d.amount_cents)}` : ""} (simulated)`;
  if (action === "reply.sent") return `To ${d.to} (simulated)`;
  if (action === "draft.edited") return Object.keys(detail).join(" and ");
  if (action === "draft.rejected" || action === "agent.failed") return String(d.reason);
  if (action === "settings.changed") return Object.keys(d.changes ?? {}).join(", ").replaceAll("_", " ");
  return "";
}
