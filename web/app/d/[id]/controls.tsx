"use client";
import { useActionState } from "react";
import { deleteDataset, resetHistory, runNow, upload } from "../../actions";

// Matches the API default (DQM_MAX_UPLOAD_MB). The API still enforces its own limit; this just avoids sending a file that will be refused.
const MAX_MB = 50;
const confirmed = (msg: string) => (e: React.FormEvent) => { if (!confirm(msg)) e.preventDefault(); };

// Rendered in three places on the page: the main action beside the title, secondary tools under it, and destructive actions last.
export default function Controls({ id, pg, part }: { id: number; pg: boolean; part: "primary" | "secondary" | "danger" }) {
  const [state, act, pending] = useActionState(upload.bind(null, id), null);
  if (part === "primary")
    return pg ? <form action={runNow.bind(null, id)}><button className="primary">Run now</button></form> : <a className="btn" href={`/d/${id}/edit`}>Edit settings</a>;
  if (part === "danger")
    return (<div className="danger-zone row">
      <form action={resetHistory.bind(null, id)} onSubmit={confirmed("Forget all past runs? Thresholds and the drift reference start over.")}><button>Reset history</button></form>
      <form action={deleteDataset.bind(null, id)} onSubmit={confirmed("Delete this dataset and all its runs? This cannot be undone.")}><button className="danger">Delete dataset</button></form>
    </div>);
  return (<>
    {!pg && (<form action={act} className="upload">
      <input type="file" name="file" accept=".csv,.parquet" required aria-label="CSV or Parquet file"
        onChange={e => { const f = e.target.files?.[0]; e.target.setCustomValidity(f && f.size > MAX_MB * 1e6 ? `That file is ${(f.size / 1e6).toFixed(0)} MB. The limit is ${MAX_MB} MB.` : ""); }} />
      <button className="primary" disabled={pending}>{pending ? "Checking" : "Upload and check"}</button>
      {state?.error && <span className="bad" role="alert">{state.error}</span>}
    </form>)}
    {pg && <p className="row" style={{ margin: "16px 0 0" }}><a href={`/d/${id}/edit`}>Edit settings</a></p>}
    {!pg && (<details>
      <summary>Run the checks on your own machine instead</summary>
      <p>Your data stays with you. Only column names, row counts, null rates, a 50-point quantile sketch of each numeric column and issue messages are sent. Add <code>--dry-run</code> to see exactly what.</p>
      <pre>{`export DQM_API_KEY=<your team key>
export DQM_PG_DSN=<read-only connection string>   # or pass a file instead of --pg-table
dqm --pg-table schema.table --server <this service's URL> --dataset ${id}`}</pre>
    </details>)}
  </>);
}
