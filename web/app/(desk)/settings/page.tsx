"use client";
import { Fragment, useEffect, useState } from "react";
import { api, currencyUnit, message } from "@/lib/api";
import { useUser } from "@/lib/user";

type Settings = {
  version: number; shop: string; limits: Record<string, number>; labels: Record<string, string>;
  policy: { id: string; section: string; text: string; rendered: string }[];
};
const HINTS: Record<string, [string, string]> = {
  auto_limit_cents: ["", "Most that can be refunded, replaced, cancelled or redirected without a person"],
  auto_per_customer: ["in 30 days", "After this, the customer's next claim waits"],
  auto_daily_cents: ["", "Across the whole shop, over 24 hours"],
  return_days: ["days", "For unused items, after delivery"],
  damage_days: ["days", "Damaged, wrong or missing items, after delivery"],
  lost_days: ["days", "Without a tracking update"],
};

export default function SettingsPage() {
  const user = useUser(), admin = user.role === "admin";
  const [s, setS] = useState<Settings>();
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);
  const [before, setBefore] = useState<Settings>();
  const take = (r: Settings) => { setS(r); setBefore(r); };
  useEffect(() => { api<Settings>("/settings").then(take, (e) => setError(message(e))); }, []);
  if (!s) return error ? <p className="notice error page">{error}</p> : null;
  const changed = JSON.stringify(s) !== JSON.stringify(before);

  async function save() {
    setError("");
    try {
      take(await api<Settings>("/settings", "PUT", { version: s!.version, limits: s!.limits, policy: Object.fromEntries(s!.policy.map((p) => [p.id, p.text])) }));
      setEditing(false);
      setSaved("Saved. New emails use this version.");
    } catch (e) {
      setError(message(e));
    }
  }
  return (
    <main className="page">
      <h1>Limits</h1>
      <p className="muted">Enforced by code. The AI never sees the automatic limits and can&apos;t change any of them.</p>
      <div className="limits">
        {Object.entries(s.labels).map(([key, label]) => {
          const cents = key.endsWith("_cents"), [unit, hint] = HINTS[key];
          return (
            <label key={key}>{label}
              <span className="unit">{cents && currencyUnit()}<input type="number" min={0} disabled={!admin} value={cents ? s.limits[key] / 100 : s.limits[key]}
                onChange={(e) => { setSaved(""); setS({ ...s, limits: { ...s.limits, [key]: Math.round((+e.target.value || 0) * (cents ? 100 : 1)) } }); }} />{!cents && unit}</span>
              <span className="hint">{hint}</span>
            </label>
          );
        })}
      </div>
      <div className="row between"><h1>Written policy</h1>{admin && !editing && <button onClick={() => setEditing(true)}>Edit wording</button>}</div>
      <p className="muted">The agent reads this for every email and names the lines it used.{editing && " Words in {braces} are filled in from the limits above."}</p>
      {s.policy.map((p, i) => (
        <Fragment key={p.id}>
          {p.section !== s.policy[i - 1]?.section && <h2 style={{ marginTop: 22 }}>{p.section}</h2>}
          <div className="line"><span className="muted">{p.id}</span>
            {editing ? <textarea aria-label={p.id} rows={3} maxLength={1000} value={p.text} onChange={(e) => { setSaved(""); setS({ ...s, policy: s.policy.map((x) => (x.id === p.id ? { ...x, text: e.target.value } : x)) }); }} /> : <p>{p.rendered}</p>}
          </div>
        </Fragment>
      ))}
      {error && <p className="notice error" role="alert" style={{ marginTop: 14 }}>{error}</p>}
      {admin && (changed || editing || saved) && (
        <div className="savebar row between"><span className="muted" role="status">{saved}</span>
          {(changed || editing) && <span className="row"><button onClick={() => { setS(before); setEditing(false); }}>Undo</button><button className="primary" disabled={!changed} onClick={save}>Save</button></span>}
        </div>
      )}
    </main>
  );
}
