"use client";
import { useEffect, useState } from "react";
import { api, message, money } from "@/lib/api";

type Insights = {
  days: number; emails: number; automatic: number; approved: number; rejected: number; waiting: number; unchanged: number; drafted: number;
  auto_refund_cents: number; person_refund_cents: number; cost_usd: number; cost_per_email: number | null; median_latency_ms: number | null;
  agent: string; stops: { label: string; count: number }[]; kinds: { label: string; automatic: number; person: number }[];
};

export default function InsightsPage() {
  const [d, setD] = useState<Insights>();
  const [error, setError] = useState("");
  useEffect(() => { api<Insights>("/insights").then(setD, (e) => setError(message(e))); }, []);
  if (!d) return error ? <p className="notice error page">{error}</p> : null;
  const ai = d.agent === "claude";
  const figures: [string, string][] = [
    ["Emails", String(d.emails)],
    ["Handled automatically", d.emails ? `${d.automatic} (${Math.round((d.automatic / d.emails) * 100)}%)` : "–"],
    ["Waiting", String(d.waiting)],
    ["Drafts approved unchanged", d.drafted ? `${d.unchanged} of ${d.drafted}` : "–"],
    ["AI cost per email", !ai ? "AI off" : d.cost_per_email === null ? "–" : `$${d.cost_per_email.toFixed(3)}`],
    ["Median time to draft", !ai || d.median_latency_ms === null ? "–" : `${(d.median_latency_ms / 1000).toFixed(1)} s`],
  ];
  const most = Math.max(1, ...d.stops.map((s) => s.count));
  return (
    <main className="page">
      <h1>Last {d.days} days</h1>
      <dl className="figures">{figures.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      <div className="split">
        <section>
          <h2>Why emails waited for a person</h2>
          {d.stops.length ? (
            <table><thead><tr><th>Check</th><th>Emails</th></tr></thead>
              <tbody>{d.stops.map((s) => <tr key={s.label}><td>{s.label}</td><td style={{ whiteSpace: "nowrap" }}><span className="bar"><span style={{ width: `${(s.count / most) * 100}%` }} /></span>{s.count}</td></tr>)}</tbody></table>
          ) : <p className="muted">Nothing has been held yet.</p>}
        </section>
        <section>
          <h2>What was done</h2>
          {d.kinds.length ? (
            <table><thead><tr><th>Action</th><th>Automatic</th><th>Approved</th></tr></thead>
              <tbody>{d.kinds.map((k) => <tr key={k.label}><td>{k.label}</td><td>{k.automatic}</td><td>{k.person}</td></tr>)}
                <tr><td>Money returned</td><td>{money(d.auto_refund_cents)}</td><td>{money(d.person_refund_cents)}</td></tr></tbody></table>
          ) : <p className="muted">Nothing has been sent yet.</p>}
        </section>
      </div>
    </main>
  );
}
