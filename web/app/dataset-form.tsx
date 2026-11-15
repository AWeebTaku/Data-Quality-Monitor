"use client";
import { useActionState } from "react";
import AlertStatus from "./alert-status";
import CostEstimate from "./cost-estimate";

const EXAMPLE = `[
  {"col": "fare_amount", "min": 0, "max": 500},
  {"col": "status", "allowed": ["open", "closed"]},
  {"col": "zip", "regex": "^\\\\d{5}$", "max_rate": 0.01}
]`;

export type Result = { error?: string; values?: Record<string, string> } | null | undefined | void;
type Action = (prev: Result, f: FormData) => Promise<Result>;
export type Initial = Record<string, any>;

// API settings -> the string each field shows.
const toFields = (i?: Initial): Record<string, string> => i ? {
  name: i.name ?? "", pg_table: i.pg_table ?? "", row_limit: i.row_limit ?? "", interval_minutes: i.interval_minutes ?? "", alert_email: i.alert_email ?? "",
  expect_every_minutes: i.expect_every_minutes ?? "", key: (i.key ?? []).join(", "), ts_col: i.ts_col ?? "", max_age_hours: i.max_age_hours ?? "",
  // stored rules carry empty fields (null, or max_rate 0 = the default); show only what was set
  rules: i.rules?.length ? JSON.stringify(i.rules.map((r: Record<string, unknown>) => Object.fromEntries(Object.entries(r).filter(([k, v]) => v !== null && !(k === "max_rate" && v === 0)))), null, 1) : "",
} : {};

export default function Form({ action, initial, submit, cancel, datasetId }: { action: Action; initial?: Initial; submit: string; cancel: string; datasetId?: number }) {
  const [state, act, pending] = useActionState(action, null);
  const res = state as { error?: string; values?: Record<string, string> } | null | undefined;
  // React clears an uncontrolled form after every action. Feeding the submitted values back as defaults means a failed submit keeps what was typed.
  const base = toFields(initial), v = (k: string) => res?.values?.[k] ?? base[k] ?? "";
  const editing = !!initial;
  return (
    <form action={act} className="form" key={res?.error ?? "ok"}>
      <label>Name<input name="name" required defaultValue={v("name")} /></label>

      <fieldset><legend>Source</legend>
        <p className="help">Leave both empty to upload files by hand or run the checks on your own machine.</p>
        <label>PostgreSQL connection string
          <input name="pg_dsn" autoComplete="off" spellCheck={false} placeholder={initial?.has_dsn ? "Leave blank to keep the stored one" : "postgresql://readonly_user:password@host/db"} /></label>
        <label>Table<input name="pg_table" placeholder="schema.table" defaultValue={v("pg_table")} /></label>
        <label>Most rows to read per run<input name="row_limit" type="number" min="1" max="1000000" inputMode="numeric" placeholder="100000" defaultValue={v("row_limit")} /></label>
        <p className="help">Tables with more rows than this are block-sampled. Up to 1,000,000.</p>
        {datasetId !== undefined && initial?.pg_table && <CostEstimate id={datasetId} />}
        <p className="help">Use a read-only database user. The connection string is stored encrypted and never shown again.{editing && " Clear the table to switch to uploads or your own runner; the stored connection string is then deleted."}</p>
      </fieldset>

      <fieldset><legend>Schedule and alerts</legend>
        <label>Alert email<input name="alert_email" type="email" defaultValue={v("alert_email")} /></label>
        {datasetId !== undefined && initial?.alert_email && initial?.alert_email_status && <AlertStatus id={datasetId} email={initial.alert_email} status={initial.alert_email_status} />}
        <p className="help">The first time an address is used, we email it a link to confirm. Nothing else is sent until it does.</p>
        <label>Run every (minutes)<input name="interval_minutes" type="number" min="5" max="525600" inputMode="numeric" defaultValue={v("interval_minutes")} /></label>
        <p className="help">Hosted PostgreSQL sources only, at most every 5 minutes. Leave empty to run on demand.</p>
        <label>Expect a run at least every (minutes)<input name="expect_every_minutes" type="number" min="1" inputMode="numeric" defaultValue={v("expect_every_minutes")} /></label>
        <p className="help">You are emailed if no run arrives within 1.5 times this long. Useful for your own runner or cron job. Needs an alert email.</p>
      </fieldset>

      <fieldset><legend>Checks</legend>
        <label>Unique key columns<input name="key" defaultValue={v("key")} placeholder="order_id, line_no" /></label>
        <p className="help">Comma separated. Used to count duplicate records. Without it, whole rows are compared.</p>
        <label>Timestamp column<input name="ts_col" defaultValue={v("ts_col")} /></label>
        <label>Stale after (hours)<input name="max_age_hours" type="number" min="0" max="87600" step="any" inputMode="decimal" defaultValue={v("max_age_hours")} /></label>
        <p className="help">Set both to be told when the newest timestamp gets too old, or neither. The column should hold dates or date-times (text in date format works too). Dates count as 00:00 UTC, and times without a time zone are read as UTC.</p>
        <label>Value rules (JSON list)
          <textarea name="rules" rows={7} placeholder={EXAMPLE} spellCheck={false} defaultValue={v("rules")} /></label>
        <p className="help">Per rule: <code>col</code>, then any of <code>min</code>, <code>max</code>, <code>allowed</code>, <code>regex</code>, <code>max_rate</code> (tolerated share of violations, 0 to 1, default 0). A rule needs at least one check, and unknown options are errors. Dates are ISO strings.</p>
      </fieldset>

      {res?.error && <p className="notice" role="alert">{res.error}</p>}
      <div className="row"><button className="primary" disabled={pending}>{pending ? "Saving" : submit}</button>
        <a href={cancel} className="btn">Cancel</a></div>
    </form>
  );
}
