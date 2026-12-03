import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlayCircle, ShareNetwork, StopCircle } from "@phosphor-icons/react";
import { Actions, Button, Check, Field, Grid, Hint, Page, Pill, Row, Rows, SecretInput, SubHeading, TextInput } from "../components/ui";
import { useServices } from "../hooks";
import { cmd, errorText } from "../lib/tauri";
import { randomText } from "../lib/dataset";
import { useApp } from "../store";

const LABEL: Record<string, [string, string]> = {
  API: ["Service", "Answers the Datasets page, runners and the web view"],
  Worker: ["Scheduler", "Runs scheduled checks and sends missed-run alerts"],
  Dashboard: ["Web dashboard", "The optional web page from a clone"],
};

export function Service() {
  const s = useApp((st) => st.settings);
  const sys = useApp((st) => st.sys);
  const cfg = useApp((st) => st.cfg);
  const setCfg = useApp((st) => st.setCfg);
  const log = useApp((st) => st.log);
  const qc = useQueryClient();
  const services = useServices();
  const up = services.data ?? [];
  const names = ["API", "Worker", ...(sys?.clone ? ["Dashboard"] : [])];
  const fail = (e: unknown) => log("service", "Error: " + errorText(e));
  const refresh = () => void qc.invalidateQueries({ queryKey: ["services"] });
  const start = useMutation({ mutationFn: (n: string) => cmd.startService(n, s.api_port, s.web_port), onSuccess: refresh, onError: fail });
  const stop = useMutation({ mutationFn: (n: string) => cmd.stopService(n), onSuccess: refresh });
  const startAll = useMutation({
    mutationFn: async () => {
      if (!s.secret.trim()) throw new Error("Save the settings first (Settings page).");
      await cmd.saveSettings(s);
      for (const n of ["API", "Worker"]) if (!up.includes(n)) await cmd.startService(n, s.api_port, s.web_port);
    },
    onSuccess: refresh, onError: fail,
  });
  const stopAll = useMutation({ mutationFn: async () => { for (const n of await cmd.runningServices()) await cmd.stopService(n); }, onSuccess: refresh });
  return (
    <Page title="Service" intro="Start and stop the service and its scheduler. Closing this window stops them." channel="service">
      <Rows>
        {names.map((n) => (
          <Row key={n} title={LABEL[n][0]} note={LABEL[n][1]} state={<Pill tone={up.includes(n) ? "ok" : undefined}>{up.includes(n) ? "Running" : "Stopped"}</Pill>}>
            <Button variant="ghost" onClick={() => (up.includes(n) ? stop.mutate(n) : start.mutate(n))}>{up.includes(n) ? "Stop" : "Start"}</Button>
          </Row>
        ))}
      </Rows>
      <Actions>
        <Button icon={<PlayCircle size={18} />} disabled={startAll.isPending} onClick={() => startAll.mutate()}>Start</Button>
        <Button variant="ghost" icon={<StopCircle size={18} />} onClick={() => stopAll.mutate()}>Stop everything</Button>
        {sys?.clone && <Button variant="ghost" onClick={() => void cmd.openDashboard(s.web_port)}>Open the web dashboard</Button>}
      </Actions>
      <WebView apiPort={s.api_port} hasKey={!!cfg.key} cfg={cfg.viewer} save={(viewer) => setCfg({ viewer })} />
    </Page>
  );

  function WebView({ apiPort, hasKey, cfg: v, save }: { apiPort: number; hasKey: boolean; cfg?: { port: number; share: boolean; code: string }; save: (v: { port: number; share: boolean; code: string }) => void }) {
    const [port, setPort] = useState(v?.port ?? 8080);
    const [code, setCode] = useState(v?.code ?? "");
    const [share, setShare] = useState(v?.share ?? false);
    const status = useQuery({ queryKey: ["viewer"], queryFn: cmd.viewerStatus });
    const urls = status.data;
    const startViewer = useMutation({
      mutationFn: async () => {
        if (!hasKey) throw new Error("Create your team first (Team and key page): the web view reads with its key.");
        save({ port, share, code: code.trim() });
        return cmd.startViewer(port, share, code.trim(), apiPort);
      },
      onSuccess: (u) => { log("service", "Web view running at " + u.join(" or ")); void qc.invalidateQueries({ queryKey: ["viewer"] }); }, onError: fail,
    });
    const stopViewer = useMutation({ mutationFn: cmd.stopViewer, onSuccess: () => { log("service", "Web view stopped."); void qc.invalidateQueries({ queryKey: ["viewer"] }); } });
    return (<>
      <SubHeading>Share a read-only web view</SubHeading>
      <Hint>A web page that only shows datasets and their runs, so teammates can look without installing anything. They cannot change anything. It needs the team key and the service running.</Hint>
      <div className="mt-3"><Grid>
        <Field label="Port"><TextInput type="number" value={port} onChange={(e) => setPort(Number(e.target.value) || 8080)} /></Field>
        <Field label="Access code"><SecretInput value={code} onChange={(e) => setCode(e.target.value)} extra={<Button variant="ghost" type="button" onClick={() => setCode(randomText(12))}>Generate</Button>} /></Field>
      </Grid></div>
      <Check checked={share} onChange={setShare} hint="Otherwise only this computer can.">Let other computers on my network open it</Check>
      <Actions>
        <Button icon={<ShareNetwork size={18} />} disabled={!!urls || startViewer.isPending} onClick={() => startViewer.mutate()}>Start the web view</Button>
        <Button variant="ghost" disabled={!urls} onClick={() => stopViewer.mutate()}>Stop</Button>
      </Actions>
      <Hint>{urls ? <>Running. Open {urls.map((u, i) => <span key={u}>{i > 0 && " or "}<code>{u}</code></span>)}</> : "Not running."}</Hint>
      <Hint>The page is plain HTTP, protected only by the access code. Share it on a network you trust, not the internet.</Hint>
    </>);
  }
}
