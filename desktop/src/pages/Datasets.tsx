import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PencilSimple, Plus, Trash } from "@phosphor-icons/react";
import { Actions, Button, Field, Hint, Page, Pill, SecretInput, SubHeading, TextInput, inputClass } from "../components/ui";
import { useConfirm } from "../components/Confirm";
import { cmd, errorText } from "../lib/tauri";
import { DATASET_FIELDS, emptyFields, rulesText, toPayload, type FieldKey, type Fields } from "../lib/dataset";
import type { DatasetDetail, DatasetRow, RunRow } from "../lib/types";
import { useApp } from "../store";

const when = (t: string | null) => (t ? new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "never");

function Result({ r }: { r: { error?: string | null; issues?: string[] } }) {
  if (r.error) return <><Pill tone="bad">error</Pill> {r.error}</>;
  if (r.issues?.length) return <>{r.issues.map((i) => <div key={i}><Pill tone="bad">issue</Pill> {i}</div>)}</>;
  return <Pill tone="ok">OK</Pill>;
}

const Th = ({ children }: { children: string }) => <th className="border-b border-line px-2 py-1.5 text-left font-medium text-mute">{children}</th>;
const Td = ({ children, className }: { children: React.ReactNode; className?: string }) => <td className={`border-b border-line px-2 py-2.5 align-top ${className ?? ""}`}>{children}</td>;

export function Datasets() {
  const cfg = useApp((s) => s.cfg);
  const setCfg = useApp((s) => s.setCfg);
  const port = useApp((s) => s.settings.api_port);
  const log = useApp((s) => s.log);
  const qc = useQueryClient();
  const [keyInput, setKeyInput] = useState(cfg.key ?? "");
  const [selected, setSelected] = useState<number | null>(null);
  const [form, setForm] = useState<{ id: number | null; initial?: DatasetDetail } | null>(null);
  const key = cfg.key ?? "";
  const list = useQuery({ queryKey: ["datasets", key, port], queryFn: () => cmd.api<DatasetRow[]>(port, key, "GET", "/datasets"), enabled: !!key });
  useEffect(() => { if (list.error) log("datasets", "Error: " + errorText(list.error)); }, [list.error, log]);
  const load = () => { if (!keyInput.trim()) return log("datasets", "Paste the team API key first. It is shown once on the Team and key page."); setCfg({ key: keyInput.trim() }); void list.refetch(); };
  const current = list.data?.find((d) => d.id === selected);
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["datasets"] }); void qc.invalidateQueries({ queryKey: ["runs"] }); };
  return (
    <Page title="Datasets" intro="What the service checks, and what it found." channel="datasets">
      <div className="mb-3.5 grid grid-cols-[1fr_auto] items-end gap-4">
        <Field label="Team API key"><SecretInput value={keyInput} placeholder="From the Team and key page" onChange={(e) => setKeyInput(e.target.value)} /></Field>
        <div className="flex gap-2">
          <Button onClick={load}>Load datasets</Button>
          <Button variant="ghost" icon={<Plus size={18} />} onClick={() => (key ? setForm({ id: null }) : log("datasets", "Paste the team API key first."))}>New dataset</Button>
        </div>
      </div>
      {current ? (
        <Detail d={current} port={port} apiKey={key} onBack={() => setSelected(null)} onChanged={refresh} onEdit={setForm} />
      ) : list.data?.length === 0 ? (
        <p className="py-6 text-mute">No datasets yet. Choose New dataset, then upload a file or give it a PostgreSQL table.</p>
      ) : list.data && (
        <table className="w-full border-collapse text-[13px]">
          <thead><tr><Th>Name</Th><Th>Source</Th><Th>Last run</Th><Th>Result</Th></tr></thead>
          <tbody>
            {list.data.map((d) => (
              <tr key={d.id} className="cursor-pointer hover:bg-sunk" onClick={() => setSelected(d.id)}>
                <Td>{d.name}</Td><Td>{d.pg ? "PostgreSQL" : "Upload or runner"}</Td>
                <Td><span className="whitespace-nowrap">{when(d.at)}</span>{d.rows != null && <small className="block text-mute">{d.rows.toLocaleString()} rows{d.sampled ? ", sample" : ""}</small>}</Td>
                <Td>{d.overdue && <><Pill tone="bad">overdue</Pill>{" "}</>}{d.at ? <Result r={d} /> : <Pill>no runs</Pill>}</Td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {form && <DatasetForm port={port} apiKey={key} id={form.id} initial={form.initial} onClose={() => setForm(null)} onSaved={() => { setForm(null); log("datasets", form.id ? "Saved." : "Dataset created."); refresh(); }} />}
    </Page>
  );
}

function Detail({ d, port, apiKey, onBack, onChanged, onEdit }: {
  d: DatasetRow; port: number; apiKey: string; onBack: () => void; onChanged: () => void; onEdit: (f: { id: number; initial: DatasetDetail }) => void;
}) {
  const log = useApp((s) => s.log);
  const confirm = useConfirm();
  const [path, setPath] = useState("");
  const runs = useQuery({ queryKey: ["runs", d.id], queryFn: () => cmd.api<RunRow[]>(port, apiKey, "GET", `/datasets/${d.id}/runs`) });
  const fail = (e: unknown) => log("datasets", "Error: " + errorText(e));
  const run = useMutation({ mutationFn: () => cmd.api(port, apiKey, "POST", `/datasets/${d.id}/run`), onSuccess: () => { log("datasets", "Run finished."); onChanged(); }, onError: fail });
  const upload = useMutation({ mutationFn: () => cmd.apiUpload(port, apiKey, d.id, path.trim()), onSuccess: () => { log("datasets", "Checked."); onChanged(); }, onError: fail });
  const edit = useMutation({ mutationFn: () => cmd.api<DatasetDetail>(port, apiKey, "GET", `/datasets/${d.id}`), onSuccess: (initial) => onEdit({ id: d.id, initial }), onError: fail });
  const clear = async () => { if (await confirm({ title: "Delete run history", intro: `Delete all run history of "${d.name}"?`, hint: "This cannot be undone." })) { try { await cmd.api(port, apiKey, "DELETE", `/datasets/${d.id}/runs`); onChanged(); } catch (e) { fail(e); } } };
  const remove = async () => { if (await confirm({ title: "Delete dataset", intro: `Delete the dataset "${d.name}" and all its runs?`, hint: "This cannot be undone." })) { try { await cmd.api(port, apiKey, "DELETE", `/datasets/${d.id}`); onBack(); onChanged(); } catch (e) { fail(e); } } };
  return (
    <div>
      <Button variant="ghost" onClick={onBack}>All datasets</Button>
      <h2 className="mt-3.5 text-[17px] font-semibold">{d.name}</h2>
      <Actions>
        {d.pg && <Button disabled={run.isPending} onClick={() => run.mutate()}>Run now</Button>}
        <Button variant="ghost" icon={<PencilSimple size={18} />} onClick={() => edit.mutate()}>Edit settings</Button>
        <Button variant="ghost" onClick={clear}>Delete run history</Button>
        <Button variant="ghost" icon={<Trash size={18} />} onClick={remove}>Delete dataset</Button>
      </Actions>
      {!d.pg && (
        <div className="mt-4.5">
          <label htmlFor="upath" className="text-[12.5px] text-mute">Check a CSV or Parquet file now (full path)</label>
          <span className="flex gap-1.5"><input id="upath" className={`${inputClass} flex-1`} placeholder="/home/me/orders.csv" value={path} onChange={(e) => setPath(e.target.value)} />
            <Button className="mt-1" disabled={!path.trim() || upload.isPending} onClick={() => upload.mutate()}>Check it</Button></span>
          <Hint>Or report from your own machine with the Bring your own runner page.</Hint>
        </div>
      )}
      <SubHeading>Run history</SubHeading>
      {runs.data?.length ? (
        <table className="w-full border-collapse text-[13px]">
          <thead><tr><Th>When</Th><Th>Rows</Th><Th>Result</Th></tr></thead>
          <tbody>{runs.data.map((r) => (
            <tr key={r.id}><Td><span className="whitespace-nowrap">{when(r.at)}</span></Td><Td>{r.rows?.toLocaleString() ?? "-"}{r.sampled && <small className="text-mute"> sample</small>}</Td><Td><Result r={r} /></Td></tr>
          ))}</tbody>
        </table>
      ) : <p className="py-6 text-mute">No runs yet. Each run is compared with the recent ones, so checks get sharper as history builds.</p>}
    </div>
  );
}

function DatasetForm({ port, apiKey, id, initial, onClose, onSaved }: { port: number; apiKey: string; id: number | null; initial?: DatasetDetail; onClose: () => void; onSaved: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [f, setF] = useState<Fields>(() => ({
    ...emptyFields(), name: initial?.name ?? "", pg_table: initial?.pg_table ?? "", row_limit: String(initial?.row_limit ?? ""), alert_email: initial?.alert_email ?? "",
    interval_minutes: String(initial?.interval_minutes ?? ""), expect_every_minutes: String(initial?.expect_every_minutes ?? ""), key: (initial?.key ?? []).join(", "),
    ts_col: initial?.ts_col ?? "", max_age_hours: String(initial?.max_age_hours ?? ""), rules: rulesText(initial?.rules),
  }));
  const [error, setError] = useState("");
  useEffect(() => { ref.current?.showModal(); }, []);
  const save = useMutation({
    mutationFn: () => cmd.api(port, apiKey, id ? "PUT" : "POST", id ? `/datasets/${id}` : "/datasets", toPayload(f, !!id)),
    onSuccess: onSaved, onError: (e) => setError(errorText(e)),
  });
  const set = (k: FieldKey, v: string) => setF({ ...f, [k]: v });
  return (
    <dialog ref={ref} onClose={onClose} className="w-[min(640px,92vw)] max-h-[88vh] overflow-auto rounded-lg border border-line bg-surface p-5">
      <form onSubmit={(e) => { e.preventDefault(); setError(""); save.mutate(); }}>
        <h2 className="mb-2.5 text-base font-semibold">{id ? "Edit dataset" : "New dataset"}</h2>
        <div className="grid gap-3">
          {DATASET_FIELDS.map(({ k, label, type, ph }) => (
            <Field key={k} label={label}>
              {type === "password"
                ? <SecretInput value={f[k]} placeholder={k === "pg_dsn" && initial?.has_dsn ? "Leave blank to keep the stored one" : ph} onChange={(e) => set(k, e.target.value)} />
                : <TextInput type={type} step={type === "number" ? "any" : undefined} value={f[k]} placeholder={ph} autoComplete="off" onChange={(e) => set(k, e.target.value)} />}
            </Field>
          ))}
          <Field label="Value rules, a JSON list. Per rule: col, then any of min, max, allowed, regex, max_rate">
            <textarea rows={7} spellCheck={false} value={f.rules} onChange={(e) => set("rules", e.target.value)} className={`${inputClass} font-mono text-xs`}
              placeholder={'[\n  {"col": "fare_amount", "min": 0, "max": 500},\n  {"col": "status", "allowed": ["open", "closed"]}\n]'} />
          </Field>
        </div>
        <Hint>Leave the source empty to check uploads or use your own runner. The connection string is stored encrypted and never shown again. Alert emails get one confirmation message first.</Hint>
        {error && <p className="mt-2.5 text-bad">{error}</p>}
        <Actions><Button type="submit" disabled={save.isPending}>Save</Button><Button type="button" variant="ghost" onClick={() => ref.current?.close()}>Cancel</Button></Actions>
      </form>
    </dialog>
  );
}
