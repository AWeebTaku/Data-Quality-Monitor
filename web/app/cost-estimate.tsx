"use client";
import { useRef, useState, useTransition } from "react";
import { estimateCost, type Cost } from "./actions";

const bytes = (n: number | null) => n === null ? "unknown size" : n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : n < 1e9 ? `${(n / 1e6).toFixed(n < 1e7 ? 1 : 0)} MB` : `${(n / 1e9).toFixed(1)} GB`;
const secs = (s: number | null) => s === null ? "" : s < 1 ? ", under 1 s" : s < 90 ? `, about ${Math.round(s)} s` : `, about ${Math.round(s / 60)} min`;
const n = (x: number) => x.toLocaleString("en");

// Asks the server to plan (not run) a read of this dataset's table, using the row limit currently typed in the form.
export default function CostEstimate({ id }: { id: number }) {
  const box = useRef<HTMLDivElement>(null);
  const [res, setRes] = useState<{ data?: Cost; error?: string } | null>(null);
  const [pending, start] = useTransition();
  const run = () => {
    const limit = String(new FormData(box.current!.closest("form")!).get("row_limit") ?? "");
    start(async () => setRes(await estimateCost(id, limit)));
  };
  const c = res?.data;
  return (
    <div className="estimate" ref={box}>
      <div className="row"><button type="button" onClick={run} disabled={pending}>{pending ? "Estimating" : "Estimate cost"}</button>
        <span className="help" style={{ margin: 0 }}>Plans the read with the saved connection and the row limit above. Nothing is read.</span></div>
      {res?.error && <p className="notice" role="alert" style={{ marginTop: 12 }}>{res.error}</p>}
      {c && (<div aria-live="polite">
        <ul>
          <li><strong>Table:</strong> about {n(c.estimated_rows)} rows, {bytes(c.table_bytes)} on disk{!c.from_stats && ". PostgreSQL has no statistics for it yet, so this is a rough planner guess"}.</li>
          <li><strong>At {n(c.limit)} rows:</strong> {c.sampled ? "a block sample" : "the whole table"}, {n(c.at_limit.rows)} rows, about {bytes(c.at_limit.bytes)} read{secs(c.at_limit.seconds)}.{c.at_limit.over_timeout && ` Likely to pass the ${c.timeout_seconds} s read timeout.`}</li>
          <li><strong>Full check:</strong> {n(c.full.rows)} rows, about {bytes(c.full.bytes)}{secs(c.full.seconds)}.{" "}
            {c.full.fits_row_limit ? "Within the 1,000,000 row limit for one hosted run." : "Over the 1,000,000 row limit, so a hosted run cannot read it all. Use your own runner for a full check."}
            {c.full.over_timeout && ` Likely to pass the ${c.timeout_seconds} s read timeout.`}</li>
        </ul>
        <p className="help">{c.based_on ? `Time is scaled from the last run (${n(c.based_on.rows)} rows in ${c.based_on.seconds < 0.1 ? "under 0.1" : c.based_on.seconds.toFixed(1)} s), so treat it as a rough guide.${c.based_on.seconds < 1 ? " That run was very short, and fixed costs such as connecting dominate short runs, so larger reads may take noticeably longer than this suggests." : ""}` : "No run yet, so there is no time estimate. Run the dataset once to get one."} Bytes are rows times PostgreSQL's average row width.</p>
      </div>)}
    </div>
  );
}
