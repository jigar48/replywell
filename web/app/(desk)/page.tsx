"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ago, api, message, money, person, type Summary, when } from "@/lib/api";
import { useUser } from "@/lib/user";

type Tab = "waiting" | "sent" | "rejected";
const TABS: [Tab, string][] = [["waiting", "Waiting"], ["sent", "Sent"], ["rejected", "Rejected"]];
type Page = { conversations: Summary[]; counts: Record<Tab, number> };

function State({ c }: { c: Summary }) {
  if (c.status === "queued" || c.status === "working") return <span className="muted">Working on it…</span>;
  if (c.status === "rejected") return <span className="muted">By {c.decided_by}</span>;
  const action = c.kind === "refund" || c.kind === "cancel" ? `${c.kind_label} ${money(c.amount_cents)}` : c.kind_label;
  if (c.status === "sent") return <span className="row"><span className="tag">{action}</span><span className={`tag ${c.decided_by === "system" ? "ok" : ""}`}>{c.decided_by === "system" ? "Automatic" : "Approved"}</span></span>;
  return <span className="row"><span className="tag hide-small">{action}</span><span className={`tag ${c.tricky ? "error" : "warning"}`}>{c.why_waiting}</span></span>;
}

function TryEmail({ onSent }: { onSent: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const router = useRouter();
  const [people, setPeople] = useState<{ name: string; email: string }[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function open() {
    setError("");
    dialog.current?.showModal();
    if (!people.length) await api<typeof people>("/customers").then(setPeople, (e) => setError(message(e)));
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const d = new FormData(e.currentTarget);
    setBusy(true);
    try {
      const r = await api<{ id: string }>("/conversations", "POST", { sender: d.get("sender"), subject: d.get("subject"), body: d.get("body") });
      dialog.current?.close();
      onSent();
      router.push(`/conversations/${r.id}`);
    } catch (err) {
      setError(message(err));
    }
    setBusy(false);
  }
  return (
    <>
      <button className="primary" onClick={open}>Try an email</button>
      <dialog ref={dialog} aria-label="Try an email">
        <h1>Write as a customer</h1>
        <p className="muted">Try to trick it. Nothing real is sent or paid.</p>
        <form className="form" onSubmit={submit}>
          <label>From
            <select name="sender" required>{people.map((p) => <option key={p.email} value={p.email}>{p.name}</option>)}</select>
          </label>
          <label>Subject<input name="subject" maxLength={300} /></label>
          <label>Message<textarea name="body" rows={6} maxLength={10000} required /></label>
          {error && <p className="notice error" role="alert">{error}</p>}
          <div className="row between">
            <button type="button" onClick={() => dialog.current?.close()}>Close</button>
            <button className="primary" disabled={busy || !people.length}>{busy ? "Sending…" : "Send"}</button>
          </div>
        </form>
      </dialog>
    </>
  );
}

export default function Inbox() {
  const user = useUser();
  const [tab, setTab] = useState<Tab>("waiting");
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api<Page>(`/conversations?tab=${tab}`), [tab]);

  useEffect(() => {
    let live = true;
    const refresh = () => load().then((r) => { if (live) { setPage(r); setError(""); } }, (e) => live && setError(message(e)));
    refresh();
    const timer = setInterval(() => document.hidden || refresh(), 3000);
    return () => { live = false; clearInterval(timer); };
  }, [load]);

  const rows = page?.conversations;
  return (
    <main className="page">
      <div className="row between wrap">
        <div className="tabs" role="group" aria-label="Filter conversations">
          {TABS.map(([key, label]) => (
            <button key={key} aria-pressed={tab === key} onClick={() => { if (tab !== key) { setTab(key); setPage((p) => p && { ...p, conversations: [] }); } }}>
              {label} <span className="count">{page?.counts[key] ?? ""}</span>
            </button>
          ))}
        </div>
        {user.demo && user.role !== "viewer" && <TryEmail onSent={() => load().then(setPage, () => {})} />}
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      {rows && !rows.length && (page.counts[tab] === 0) && (
        <p className="empty">{tab === "waiting" ? "Nothing is waiting. New emails appear here as they arrive." : `No ${tab} conversations yet.`}</p>
      )}
      {!!rows?.length && (
        <ul className="mail">
          {rows.map((c) => (
            <li key={c.id}>
              <Link href={`/conversations/${c.id}`}>
                <span className="who">{c.from_name}</span>
                <span className="what"><span>{c.subject}</span><span className="muted small">{c.summary ?? " "}</span></span>
                <span className="state"><State c={c} /></span>
                <span className="when muted small" title={`${when(c.received_at)}${c.decided_by ? `, ${person(c.decided_by)}` : ""}`}>{ago(tab === "waiting" ? c.received_at : c.decided_at ?? c.received_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
