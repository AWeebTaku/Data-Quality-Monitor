import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Trash } from "@phosphor-icons/react";
import { Actions, Button, Field, Grid, Hint, Page, Radio, SecretInput, SubHeading, TextInput, inputClass } from "../components/ui";
import { cmd, errorText } from "../lib/tauri";
import type { Profile } from "../lib/types";
import { useApp } from "../store";

const blank = (key: string): Profile => ({ server: "http://localhost:8000", key, dataset: 0, source: "file", path: "", table: "", pg_dsn: "", row_limit: 100000 });
const EVERY = [[5, "5 minutes"], [15, "15 minutes"], [30, "30 minutes"], [60, "hour"], [360, "6 hours"], [1440, "day"]] as const;

export function Runner() {
  const log = useApp((s) => s.log);
  const key = useApp((s) => s.cfg.key ?? "");
  const busy = useApp((s) => s.runnerBusy);
  const setBusy = useApp((s) => s.setRunnerBusy);
  const qc = useQueryClient();
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: cmd.listProfiles });
  const [p, setP] = useState<Profile>(() => blank(key));
  const [name, setName] = useState("");
  const [every, setEvery] = useState(60);
  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => setP({ ...p, [k]: v });
  const fail = (e: unknown) => log("runner", "Error: " + errorText(e));
  const pick = (n: string) => { setName(n); const found = profiles.data?.[n]; if (found) setP(found); else if (!n) setP(blank(key)); };
  const run = (dry: boolean) => { setBusy(true); log("runner", dry ? "Running a preview..." : "Running the checks here and uploading the result..."); cmd.runRunner(p, dry).catch((e) => { fail(e); setBusy(false); }); };
  const save = useMutation({ mutationFn: () => cmd.saveProfile(name, p), onSuccess: (m) => { log("runner", m); void qc.invalidateQueries({ queryKey: ["profiles"] }); }, onError: fail });
  const del = useMutation({ mutationFn: () => cmd.deleteProfile(name), onSuccess: () => { log("runner", `Deleted '${name}'.`); setName(""); void qc.invalidateQueries({ queryKey: ["profiles"] }); }, onError: fail });
  const schedule = useMutation({ mutationFn: (minutes: number | null) => cmd.setSchedule(name.trim(), minutes), onSuccess: (m) => log("runner", m || "Done."), onError: fail });
  return (
    <Page title="Bring your own runner" intro="For data that must not leave this machine. The checks run here and only the result is uploaded. In Datasets, create the dataset without a source first." channel="runner">
      <div className="mb-4">
        <label htmlFor="prof" className="text-[12.5px] text-mute">Saved setup</label>
        <span className="flex items-center gap-1.5">
          <select id="prof" className={`${inputClass} flex-1`} value={profiles.data?.[name] ? name : ""} onChange={(e) => pick(e.target.value)}>
            <option value="">New setup</option>{Object.keys(profiles.data ?? {}).map((n) => <option key={n}>{n}</option>)}
          </select>
          <input aria-label="Name" className={`${inputClass} flex-1`} placeholder="Name for a new setup" value={name} onChange={(e) => setName(e.target.value)} />
          <Button variant="ghost" className="mt-1 px-2" aria-label="Delete this setup" disabled={!profiles.data?.[name]} onClick={() => del.mutate()}><Trash size={18} /></Button>
        </span>
      </div>
      <Grid>
        <Field label="Server address"><TextInput value={p.server} onChange={(e) => set("server", e.target.value)} /></Field>
        <Field label="Dataset id"><TextInput type="number" min={1} value={p.dataset || ""} onChange={(e) => set("dataset", Number(e.target.value) || 0)} /></Field>
        <Field label="Team API key" className="col-span-full"><SecretInput value={p.key} onChange={(e) => set("key", e.target.value)} /></Field>
      </Grid>
      <fieldset className="mb-3.5 flex min-w-0 flex-wrap gap-2">
        <legend className="mb-1.5 w-full text-[12.5px] text-mute">What to check</legend>
        <Radio name="src" value="file" current={p.source} onChange={(v) => set("source", v)} title="A CSV or Parquet file" />
        <Radio name="src" value="pg" current={p.source} onChange={(v) => set("source", v)} title="A PostgreSQL table" />
      </fieldset>
      {p.source === "file" ? (
        <Field label="File, full path"><TextInput value={p.path} placeholder="/home/me/data/orders.parquet" onChange={(e) => set("path", e.target.value)} /></Field>
      ) : (<>
        <Field label="Connection string, use a read-only user"><SecretInput value={p.pg_dsn} placeholder="postgresql://readonly:password@host/db" onChange={(e) => set("pg_dsn", e.target.value)} /></Field>
        <div className="mt-3"><Grid>
          <Field label="Table"><TextInput value={p.table} placeholder="public.orders" onChange={(e) => set("table", e.target.value)} /></Field>
          <Field label="Most rows to read"><TextInput type="number" value={p.row_limit} onChange={(e) => set("row_limit", Number(e.target.value) || 100000)} /></Field>
        </Grid></div>
      </>)}
      <Actions>
        <Button variant="ghost" icon={<Eye size={18} />} disabled={busy} onClick={() => run(true)}>Preview what would be sent</Button>
        <Button disabled={busy} onClick={() => run(false)}>Run now</Button>
        <Button variant="ghost" disabled={save.isPending} onClick={() => save.mutate()}>Save this setup</Button>
      </Actions>
      <Hint>Sent: column names and types, row count, duplicate rate, each column's share of empty values, a 50-point sketch of numeric distributions, and the issue messages. Never sent: cell values, text contents, or your connection string. The preview shows it exactly.</Hint>
      <SubHeading>Schedule</SubHeading>
      <Hint>Uses cron, or Task Scheduler on Windows. Save the setup first: the schedule runs the saved version.</Hint>
      <Actions>
        <label className="flex items-center gap-2 text-ink">Every
          <select className={`${inputClass} !mt-0 w-auto`} value={every} onChange={(e) => setEvery(Number(e.target.value))}>{EVERY.map(([m, l]) => <option key={m} value={m}>{l}</option>)}</select>
        </label>
        <Button disabled={schedule.isPending} onClick={() => schedule.mutate(every)}>Schedule it</Button>
        <Button variant="ghost" disabled={schedule.isPending} onClick={() => schedule.mutate(null)}>Remove schedule</Button>
      </Actions>
      <Hint>Also set "Expect a run at least every N minutes" on the dataset, so you are emailed if the schedule stops.</Hint>
    </Page>
  );
}
