import type { Dataset, Run } from "./api";

export function Badge({ tone, children }: { tone?: "ok" | "bad"; children: React.ReactNode }) {
  return <span className={`badge ${tone ?? ""}`}>{children}</span>;
}

// "N issues" / "Healthy" / "Source error" / "Never run", plus an Overdue badge when the dataset has gone quiet.
export function StatusBadges({ d }: { d: Pick<Dataset, "at" | "error" | "issues" | "overdue"> }) {
  const n = d.issues?.length ?? 0;
  return (<span className="badges">
    {d.at === null ? <Badge>Never run</Badge> : d.error ? <Badge tone="bad">Source error</Badge>
      : n ? <Badge tone="bad">{n} issue{n > 1 ? "s" : ""}</Badge> : <Badge tone="ok">Healthy</Badge>}
    {d.overdue && <Badge tone="bad">Overdue</Badge>}
  </span>);
}

// Server time zone is not the reader's, so: relative for recent runs, UTC for older ones. Full UTC stamp in the tooltip.
export function When({ at }: { at: string | null }) {
  if (!at) return <span className="mut">Never</span>;
  const t = new Date(at), s = (Date.now() - t.getTime()) / 1000, utc = t.toISOString().slice(0, 16).replace("T", " ") + " UTC";
  const rel = s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : s < 7 * 86400 ? `${Math.floor(s / 86400)} d ago` : utc;
  return <time dateTime={at} title={utc} className="mut">{rel}</time>;
}

// "missing: 'amount' null rate 16.7%" -> tag "missing" + message
export function Issues({ run }: { run: Pick<Run, "issues" | "error"> }) {
  if (run.error) return <span className="bad">Could not read the source ({run.error.replace(/^source error: /, "")})</span>;
  if (!run.issues.length) return <Badge tone="ok">Healthy</Badge>;
  return (<ul className="issues">{run.issues.map(i => {
    const [tag, ...rest] = i.split(": ");
    return <li key={i}><span className="tag">{tag}</span><span className="msg">{rest.join(": ")}</span></li>;
  })}</ul>);
}
