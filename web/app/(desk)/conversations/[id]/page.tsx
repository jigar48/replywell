"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { type Action, actionLabel, api, type AuditEvent, type Check, currencyName, day, type Detail, eventDetail, type Kind, message, money, type Order, person, type Summary, when } from "@/lib/api";
import { useUser } from "@/lib/user";

const plain = (a: Action, d: Detail) => {
  const order = d.orders.find((o) => o.number === a.order_number);
  const names = a.items.map((i) => `${i.quantity} × ${order?.items.find((x) => x.sku === i.sku)?.name ?? i.sku}`);
  if (a.include_shipping) names.push("shipping fee");
  return names.join(", ");
};
const title = (a: Action, d: Detail) => (a.kind === "refund" || a.kind === "cancel" ? `${d.kinds[a.kind]}: ${money(a.amount_cents)}` : d.kinds[a.kind]);

function Checks({ checks }: { checks: Check[] }) {
  const bad = checks.filter((c) => !c.ok), good = checks.filter((c) => c.ok);
  return (
    <>
      <ul className="checks">
        {bad.map((c) => <li key={c.code}><span className="no" aria-label="Stopped">✕</span><span><strong>{c.problem}.</strong> {c.detail}</span></li>)}
      </ul>
      <details>
        <summary className="small">{bad.length ? `${good.length} other checks passed` : `All ${good.length} checks passed`}</summary>
        <ul className="checks small">{good.map((c) => <li key={c.code}><span className="yes" aria-label="Passed">✓</span><span>{c.label}</span></li>)}</ul>
      </details>
    </>
  );
}

function ActionForm({ d, action, onChange }: { d: Detail; action: Action; onChange: (a: Action) => void }) {
  const order = d.orders.find((o) => o.number === action.order_number);
  const worth = (a: Action, o?: Order) => (o ? a.items.reduce((s, i) => s + i.quantity * (o.items.find((x) => x.sku === i.sku)?.unit_cents ?? 0), 0) + (a.include_shipping ? o.shipping_cents : 0) : 0);
  // Changing what is covered fills in the matching amount; a person can still lower it.
  const cover = (change: Partial<Action>) => { const next = { ...action, ...change }; onChange({ ...next, amount_cents: next.kind === "refund" ? worth(next, order) : next.amount_cents }); };
  const items = action.kind === "refund" || action.kind === "replacement";
  return (
    <div className="form">
      <label>Action
        <select value={action.kind} onChange={(e) => onChange({ ...action, kind: e.target.value as Kind, order_number: action.order_number ?? d.orders[0]?.number ?? null })}>
          {Object.entries(d.kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      {action.kind !== "none" && (
        <label>Order
          <select value={order?.number ?? ""} onChange={(e) => onChange({ ...action, order_number: e.target.value, items: [], amount_cents: 0, include_shipping: false })}>
            {!order && <option value="">Choose</option>}
            {d.orders.map((o) => <option key={o.number}>{o.number}</option>)}
          </select>
        </label>
      )}
      {items && order && (
        <div className="qty">
          {order.items.map((i) => (
            <label key={i.sku} style={{ display: "contents" }}>
              <span>{i.name} <span className="muted">({money(i.unit_cents)})</span></span>
              <input type="number" min={0} max={i.quantity} value={action.items.find((x) => x.sku === i.sku)?.quantity ?? 0}
                onChange={(e) => {
                  const q = Math.max(0, Math.min(i.quantity, Math.trunc(+e.target.value || 0)));
                  cover({ items: [...action.items.filter((x) => x.sku !== i.sku), ...(q ? [{ sku: i.sku, quantity: q }] : [])] });
                }} />
            </label>
          ))}
        </div>
      )}
      {action.kind === "refund" && order && (
        <>
          <label className="tick"><input type="checkbox" checked={action.include_shipping} onChange={(e) => cover({ include_shipping: e.target.checked })} />Include the shipping fee ({money(order.shipping_cents)})</label>
          <label>Amount in {currencyName()}
            <input type="number" min={0} step="0.01" value={action.amount_cents / 100} onChange={(e) => onChange({ ...action, amount_cents: Math.round((+e.target.value || 0) * 100) })} />
          </label>
        </>
      )}
      {action.kind === "address_change" && <label>New address<input value={action.new_address ?? ""} onChange={(e) => onChange({ ...action, new_address: e.target.value })} /></label>}
    </div>
  );
}

function OrderFacts({ o, focus }: { o: Order; focus: boolean }) {
  return (
    <div className="order">
      <p className="row between"><strong className={focus ? "focus" : ""}>{o.number}</strong><span>{o.status[0].toUpperCase() + o.status.slice(1)}{o.delivered_at ? ` ${day(o.delivered_at)}` : ""}</span></p>
      {o.items.map((i) => <p key={i.sku} className="row between"><span>{i.quantity} × {i.name}{i.settled ? <span className="muted"> ({i.settled} already settled)</span> : ""}</span><span>{money(i.unit_cents * i.quantity)}</span></p>)}
      <p className="row between"><span>{o.shipping_method === "express" ? "Express" : "Standard"} shipping</span><span>{money(o.shipping_cents)}</span></p>
      <p className="row between"><strong>Total</strong><strong>{money(o.total_cents)}</strong></p>
      {o.refunded_cents > 0 && <p className="row between"><span>Refunded</span><span>{money(o.refunded_cents)}</span></p>}
      <p className="muted">{o.address}</p>
      {o.latest && <p className="muted">{o.latest.text}, {day(o.latest.at)}</p>}
      {o.note && <p className="muted">Customer&apos;s note: “{o.note}”</p>}
    </div>
  );
}

export default function Conversation() {
  const { id } = useParams<{ id: string }>();
  const user = useUser(), router = useRouter();
  const [d, setD] = useState<Detail>();
  const [action, setAction] = useState<Action>();
  const [reply, setReply] = useState("");
  const [checks, setChecks] = useState<Check[]>([]);
  const [editing, setEditing] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [history, setHistory] = useState<AuditEvent[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const show = useCallback((r: Detail) => {
    setD(r);
    setAction(r.action ?? undefined);
    setReply(r.reply ?? "");
    setChecks(r.checks);
    setEditing(false);
    api<AuditEvent[]>(`/conversations/${r.id}/history`).then(setHistory, () => {});
  }, []);
  const load = useCallback(() => api<Detail>(`/conversations/${id}`).then(show, (e) => setError(message(e))), [id, show]);
  useEffect(() => { load(); }, [load]);

  const working = d?.status === "queued" || d?.status === "working";
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
  }, [working, load]);

  // Check an edited draft again as it is typed.
  const changed = !!d && !!action && d.status === "waiting" && (reply !== (d.reply ?? "") || JSON.stringify(action) !== JSON.stringify(d.action));
  useEffect(() => {
    if (!d || !action || !changed) { if (d) setChecks(d.checks); return; }
    let live = true;
    const timer = setTimeout(() => api<{ checks: Check[] }>(`/conversations/${d.id}/check`, "POST", { action, reply }).then((r) => live && setChecks(r.checks), () => {}), 350);
    return () => { live = false; clearTimeout(timer); };
  }, [d, action, reply, changed]);

  if (!d) return error ? <p className="notice error page">{error}</p> : null;

  async function send(path: string, body: object, next: boolean) {
    setBusy(true);
    setError("");
    try {
      const r = await api<Detail>(`/conversations/${d!.id}/${path}`, "POST", { version: d!.version, ...body });
      setRejecting(false);
      show(r);
      if (next) {
        const { conversations } = await api<{ conversations: Summary[] }>("/conversations?tab=waiting");
        const other = conversations.find((c) => c.status === "waiting");
        router.push(other ? `/conversations/${other.id}` : "/");
      }
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
  }

  const open = d.status === "waiting" && user.role !== "viewer";
  const blocked = checks.some((c) => c.level === "block" && !c.ok);
  const verb = !action || action.kind === "none" ? "Send reply" : action.kind === "refund" ? `Refund ${money(action.amount_cents)} and send`
    : action.kind === "replacement" ? "Replace and send" : action.kind === "cancel" ? "Cancel order and send" : "Change address and send";
  const used = d.facts.filter((f) => f.used), rest = d.facts.filter((f) => !f.used);

  return (
    <main className="talk">
      <Link href="/">← Inbox</Link>
      {error && <p className="notice error" role="alert" style={{ marginTop: 12 }}>{error}</p>}
      <div className="cols">
        <div>
          <section className="block email o1">
            <h1 style={{ marginBottom: 2 }}>{d.subject}</h1>
            <div className="muted small">{d.from_name}, {d.from_email}{d.sender_verified ? "" : " (not confirmed)"}, {when(d.received_at)}</div>
            <p className="text">{d.body}</p>
          </section>
          <section className="block o3">
            <h2>{d.status === "sent" ? "Reply sent" : "Draft reply"}</h2>
            {working ? <p className="muted">Looking up the order and writing a reply…</p>
              : open ? <textarea className="reply" aria-label="Draft reply" value={reply} rows={Math.min(20, reply.split("\n").reduce((n, l) => n + 1 + Math.floor(l.length / 85), 2))} onChange={(e) => setReply(e.target.value)} />
                : <div className="reply sent">{d.reply || "No reply."}</div>}
          </section>
          {!working && (
            <section className="block o4" id="why">
              <h2>Why</h2>
              {!used.length && !d.policy.length && <p className="muted">Nothing was cited.</p>}
              <ul className="why">
                {used.map((f) => <li key={f.id}><span className="id">{f.id}</span><span>{f.text}</span></li>)}
                {d.policy.map((p) => <li key={p.id}><span className="id">{p.id}</span><span>{p.text}</span></li>)}
              </ul>
              {!!rest.length && <details><summary className="small">{rest.length} other facts looked up</summary><ul className="why">{rest.map((f) => <li key={f.id}><span className="id">{f.id}</span><span>{f.text}</span></li>)}</ul></details>}
            </section>
          )}
        </div>
        <div>
          {!working && action && (
            <section className="block o2" id="proposal">
              <h2>{d.status === "sent" ? (d.decided_by === "system" ? "Done automatically" : `Approved by ${d.decided_by}`) : d.status === "rejected" ? `Rejected by ${d.decided_by}` : "Proposed action"}</h2>
              <div className={`proposal ${d.status === "waiting" ? "held" : ""}`}>
                <div className="row between"><span className="big">{title(action, d)}</span>{open && !editing && <button onClick={() => setEditing(true)}>Edit</button>}</div>
                {action.kind !== "none" && <div>{action.order_number}{plain(action, d) && action.kind !== "cancel" && `: ${plain(action, d)}`}{action.new_address && `: ${action.new_address}`}</div>}
                {d.summary && <div className="muted small" style={{ marginTop: 6 }}>{d.summary}</div>}
                {d.reject_reason && <p className="notice" style={{ margin: "10px 0 0" }}>{d.reject_reason}</p>}
                {editing && <ActionForm d={d} action={action} onChange={setAction} />}
                <Checks checks={checks} />
              </div>
            </section>
          )}
          <section className="block o5" id="orders">
            <h2>{d.from_name}&apos;s orders</h2>
            {d.orders.length ? d.orders.map((o) => <OrderFacts key={o.number} o={o} focus={o.number === action?.order_number} />) : <p className="muted">No orders under this email address.</p>}
          </section>
          <details className="block o6">
            <summary>History ({history.length})</summary>
            <ol className="history">{history.map((e) => <li key={e.id}>{actionLabel(e.action)}{eventDetail(e) && `: ${eventDetail(e)}`} <span className="muted">{person(e.actor)}, {when(e.at)}</span></li>)}</ol>
          </details>
        </div>
      </div>
      {open && (
        <div className="actions">
          {rejecting ? (
            <form className="row" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); send("reject", { reason: new FormData(e.currentTarget).get("reason") }, true); }}>
              <input name="reason" aria-label="Why are you rejecting this?" placeholder="Why? Nothing will be sent." minLength={3} maxLength={500} required autoFocus />
              <button type="button" onClick={() => setRejecting(false)}>Back</button>
              <button className="danger" disabled={busy}>Reject</button>
            </form>
          ) : (
            <div className="row between">
              <div className="row"><button onClick={() => setRejecting(true)}>Reject…</button>
                <button className="hide-small" disabled={busy} onClick={() => send("redraft", {}, false)}>Draft again</button></div>
              <button id="approve" className="primary" disabled={busy || blocked || !reply.trim()} onClick={() => send("approve", { action, reply }, true)}>{changed ? `${verb} (edited)` : verb}</button>
            </div>
          )}
        </div>
      )}
    </main>
  );
}
