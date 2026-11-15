"use client";
import { useActionState } from "react";
import { optIn } from "../actions";

// Confirm / unsubscribe is a button, not the link itself: mail scanners open links, and a scanner must not opt anyone in or out.
export default function OptIn({ kind, token }: { kind: "confirm" | "unsubscribe"; token: string }) {
  const [res, act, pending] = useActionState(optIn.bind(null, kind), null);
  const r = res as { email?: string; error?: string } | null;
  const confirm = kind === "confirm";
  if (r?.email) return (<div className="login"><h1>{confirm ? "Alerts confirmed" : "Alerts stopped"}</h1>
    <p>{confirm ? <>Data quality alerts will now be sent to <strong>{r.email}</strong>. Every email has a link to stop them.</>
      : <>No more alerts will be sent to <strong>{r.email}</strong>, from any team using this service.</>}</p></div>);
  return (<div className="login"><h1>{confirm ? "Confirm data quality alerts" : "Stop data quality alerts"}</h1>
    <p className="sub" style={{ marginBottom: 24 }}>{confirm
      ? "Someone set this address to receive alerts when a dataset has problems. Confirm only if that is expected."
      : "This blocks alerts to your address from every team using this service. It cannot be undone from here."}</p>
    <form action={act} className="form"><input type="hidden" name="token" value={token} />
      {r?.error && <p className="notice" role="alert">{r.error}</p>}
      <button className={confirm ? "primary" : "danger"} disabled={pending || !token}>{pending ? "Working" : confirm ? "Confirm alerts" : "Stop all alerts"}</button></form></div>);
}
