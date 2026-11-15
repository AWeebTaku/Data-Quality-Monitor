"use client";
import { useState, useTransition } from "react";
import { resendConfirmation } from "./actions";

// Edit page: where the saved alert address stands, and a way to resend the opt-in email.
export default function AlertStatus({ id, email, status }: { id: number; email: string; status: string }) {
  const [msg, setMsg] = useState(""); const [pending, start] = useTransition();
  if (status === "confirmed") return <p className="help">Alerts will be sent to {email}.</p>;
  if (status === "suppressed") return <p className="help bad">{email} has opted out of all alerts from this service. Use a different address.</p>;
  return (<div className="help">Not confirmed yet. Alerts to {email} are held until its owner clicks the link we emailed.{" "}
    <button type="button" className="link" disabled={pending} onClick={() => start(async () => {
      const r = await resendConfirmation(id) as { sent?: boolean; error?: string };
      setMsg(r.error ?? (r.sent ? "Confirmation sent." : "One was already sent in the last 24 hours."));
    })}>Send it again</button> <span role="status">{msg}</span></div>);
}
