"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { api, message, setCurrency, type User } from "@/lib/api";
import { Logo } from "@/lib/logo";
import { UserContext } from "@/lib/user";

export default function DeskLayout({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState("");
  const path = usePathname();

  // Read again on every page change, so a pause by someone else shows up.
  useEffect(() => {
    api<User>("/me").then((u) => { setCurrency(u.currency); setUser(u); }, (e) => setError(message(e)));
  }, [path]);

  if (!user) return error ? <p className="notice error page">{error}</p> : null;

  async function toggle() {
    setError("");
    try {
      const r = await api<{ paused: boolean }>("/automation", "POST", { paused: !user!.paused });
      setUser({ ...user!, paused: r.paused });
    } catch (e) {
      setError(message(e));
    }
  }

  const link = (href: string, label: string) => (
    <Link href={href} aria-current={(href === "/" ? path === "/" || path.startsWith("/conversations") : path === href) ? "page" : undefined}>{label}</Link>
  );
  const locked = user.role === "viewer" || (user.paused && user.role !== "admin");
  return (
    <UserContext value={user}>
      <header className="top">
        <Link href="/" className="brand"><Logo />Replywell</Link>
        <nav>
          {link("/", "Inbox")}
          {link("/settings", "Policy and limits")}
          {link("/insights", "Insights")}
          {user.role === "admin" && link("/audit", "Audit log")}
        </nav>
        {user.demo && <span className="demo">{user.agent === "rules" ? "Demo, AI off" : "Demo"}</span>}
        <button className={`auto ${user.paused ? "off" : ""}`} onClick={toggle} disabled={locked}
          title={user.paused ? "Nothing runs without a person" : "Small, clear cases run by themselves"}>
          {user.paused ? "Paused. Resume" : "Pause automatic"}
        </button>
        <span className="who-am-i">{user.name}</span>
        <button onClick={() => api("/logout", "POST").finally(() => window.location.assign("/login"))}>Sign out</button>
      </header>
      {error && <p className="notice error page" role="alert">{error}</p>}
      {children}
    </UserContext>
  );
}
