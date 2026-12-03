import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { cmd, onEvent } from "./lib/tauri";
import { routeLog, useApp } from "./store";

/** The Rust side reports progress as events. Each one lands on the right page's output and refreshes what it changed. */
export function useTauriEvents() {
  const qc = useQueryClient();
  const log = useApp((s) => s.log);
  useEffect(() => {
    const subs = [
      onEvent<string>("log", (line) => routeLog(line, log)),
      onEvent<[string, number]>("install-done", ([id, code]) => {
        const t = code === 0 ? `Finished: ${id}.` : `The installer for ${id} did not finish (exit ${code}). See the output above.`;
        log("requirements", t); log("install", t);
        void qc.invalidateQueries({ queryKey: ["prereqs"] }); void qc.invalidateQueries({ queryKey: ["tools"] });
      }),
      onEvent<[string, boolean]>("tool-done", ([, ok]) => {
        log("install", ok ? "Installed. Open a new terminal to use the commands there."
          : "The install did not finish. See the output above. A private repository or no internet are the usual reasons.");
        void qc.invalidateQueries({ queryKey: ["tools"] }); void qc.invalidateQueries({ queryKey: ["cli-help"] });
      }),
      onEvent<null>("services", () => void qc.invalidateQueries({ queryKey: ["services"] })),
      onEvent<[number, boolean]>("runner-done", ([code, dry]) => {
        log("runner", code === 0 ? (dry ? "Preview finished. Nothing was sent." : "Done: no issues found.")
          : code === 1 ? (dry ? "Preview finished. Nothing was sent." : "Done: issues were found and sent to the server.")
          : `The runner could not finish (exit ${code}). See the message above.`);
        useApp.getState().setRunnerBusy(false);
      }),
    ];
    return () => { subs.forEach((p) => void p.then((un) => un())); };
  }, [qc, log]);
}

export const usePrereqs = () => useQuery({ queryKey: ["prereqs"], queryFn: cmd.prereqs });
export const useTools = () => useQuery({ queryKey: ["tools"], queryFn: cmd.toolStatus });
export const useServices = () => useQuery({ queryKey: ["services"], queryFn: cmd.runningServices });

/** What the sidebar ticks and the Overview page lists. `null` means still checking. */
export function useSetupStatus() {
  const settings = useApp((s) => s.settings);
  const cfg = useApp((s) => s.cfg);
  const prereqs = usePrereqs();
  const tools = useTools();
  const services = useServices();
  const kind = cfg.kind ?? "service";
  const db = useQuery({
    queryKey: ["db", settings.host, settings.port, settings.user, settings.password, settings.name],
    queryFn: () => cmd.testDb(settings), enabled: !!settings.secret.trim() && !!settings.password, retry: false, staleTime: 30_000,
  });
  const tri = (q: { isPending: boolean; data?: unknown; isError: boolean }, ok: boolean | undefined) => (q.isPending && !q.isError ? null : !!ok);
  return {
    kind,
    requirements: tri(prereqs, prereqs.data?.filter((p) => p.required).every((p) => p.ok)),
    install: tri(tools, kind === "cli" ? tools.data?.cli : tools.data?.service),
    database: !settings.secret.trim() || !settings.password ? false : db.isPending && !db.isError ? null : db.isSuccess,
    settings: !!settings.secret.trim(),
    team: !!cfg.key,
    service: tri(services, !!services.data?.includes("API") && services.data.includes("Worker")),
  };
}
