import { notFound } from "next/navigation";
import { get, Dataset, Run } from "../../api";
import { Issues, StatusBadges, When } from "../../ui";
import Chart from "./chart";
import Controls from "./controls";

export default async function Detail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const ds = await get<Dataset[]>("/datasets");
  const cur = ds.find(d => String(d.id) === id);
  if (!cur) notFound();
  const [runs, detail] = await Promise.all([get<Run[]>(`/datasets/${id}/runs`), get<{ alert_email?: string; alert_email_status?: string | null }>(`/datasets/${id}`)]);
  const asc = [...runs].reverse();
  const newestOk = runs.find(r => r.rows !== null);
  const sample = newestOk?.sampled ? newestOk : null;
  return (<>
    <a className="crumb" href="/">All datasets</a>
    <div className="page-head">
      <div><h1>{cur.name}</h1><StatusBadges d={cur} /></div>
      <Controls id={cur.id} pg={cur.pg} part="primary" />
    </div>
    {cur.overdue && <p className="notice" role="alert">No run has arrived{cur.at ? " since " : " yet"}{cur.at && <When at={cur.at} />}. One is expected every {cur.expect_every_minutes} minutes.</p>}
    {detail.alert_email && detail.alert_email_status && detail.alert_email_status !== "confirmed" && (
      <p className="note">{detail.alert_email_status === "suppressed"
        ? `${detail.alert_email} has opted out of all alerts from this service, so no alerts are being sent. Use a different address in Edit settings.`
        : `Alerts to ${detail.alert_email} are on hold: its owner has not confirmed yet. We emailed a confirmation link; you can send it again in Edit settings.`}</p>)}
    <Controls id={cur.id} pg={cur.pg} part="secondary" />
    {sample && (<div className="note">
      <p><strong>Sampled dataset.</strong> Checks ran on {sample.rows?.toLocaleString("en")} rows read from a table of about {sample.estimated_rows?.toLocaleString("en")}.</p>
      <details><summary>What a sample can and cannot tell you</summary>
        <ul>
          <li>Missing values, drift and value rules are estimated from the sample. Small shifts can hide in sampling noise.</li>
          <li>Duplicates are undercounted, because two copies of a row rarely both land in the sample. The rate shown tends to be too low.</li>
          <li>Row-count checks are off: the sample's size says nothing about the table's size.</li>
          <li>The sample is made of whole database pages, so rows written together arrive together. Data ordered by time can sample unevenly.</li>
          <li>The table size is PostgreSQL's own estimate, refreshed only when the table is vacuumed or analyzed, so it can be out of date.</li>
          <li>To check every row, raise the row limit in Edit settings, or run the checks on your own machine.</li>
        </ul>
      </details>
    </div>)}
    {runs.length === 0 ? (
      <div className="empty" style={{ marginTop: 24 }}><p>No runs yet. Each run is compared against the recent ones, so checks get sharper as history builds.</p></div>
    ) : (<>
      {runs.some(r => r.rows !== null) && <div className="stats">
        <Chart label={sample ? "Rows read (sample)" : "Rows"} kind="rows" points={asc.map(r => ({ t: r.at, v: r.rows }))} />
        <Chart label="Worst column null rate" kind="rate" points={asc.map(r => ({ t: r.at, v: r.max_null_rate }))} />
        <Chart label="Issues per run" kind="count" points={asc.map(r => ({ t: r.at, v: r.error ? null : r.issues.length }))} />
      </div>}
      <h2>Run history</h2>
      <table className="tbl"><thead><tr><th>When</th><th className="num">Rows</th><th>Result</th></tr></thead><tbody>
        {runs.map(r => (<tr key={r.id}><td><When at={r.at} /></td><td className="num">{r.rows?.toLocaleString() ?? "-"}{r.sampled && <span className="mut sample-tag"> sample</span>}</td><td><Issues run={r} /></td></tr>))}
      </tbody></table></>)}
    <Controls id={cur.id} pg={cur.pg} part="danger" />
  </>);
}
