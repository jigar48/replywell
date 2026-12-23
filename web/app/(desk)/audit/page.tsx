"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { actionLabel, api, type AuditEvent, eventDetail, message, person, when } from "@/lib/api";

export default function Audit() {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const load = (before?: number) =>
    api<AuditEvent[]>(`/audit${before ? `?before=${before}` : ""}`).then((page) => {
      setEvents((old) => (before ? [...old, ...page] : page));
      setMore(page.length === 100);
    }, (e) => setError(message(e)));
  useEffect(() => { load(); }, []);
  return (
    <main className="page">
      <h1>Audit log</h1>
      <p className="muted">Entries can be added but never changed or removed.</p>
      {error && <p className="notice error">{error}</p>}
      <div className="scroll">
        <table className="log">
          <thead><tr><th>Time</th><th>Who</th><th>Action</th><th>Detail</th><th>Email</th></tr></thead>
          <tbody>{events.map((e) => (
            <tr key={e.id}><td>{when(e.at)}</td><td>{person(e.actor)}</td><td>{actionLabel(e.action)}</td><td>{eventDetail(e)}</td>
              <td>{e.conversation_id && <Link className="mono" href={`/conversations/${e.conversation_id}`}>{e.conversation_id.slice(0, 8)}</Link>}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {more && <button onClick={() => load(events.at(-1)?.id)}>Show older</button>}
    </main>
  );
}
