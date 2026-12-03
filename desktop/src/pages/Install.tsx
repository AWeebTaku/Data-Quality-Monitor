import { useMutation } from "@tanstack/react-query";
import { DownloadSimple } from "@phosphor-icons/react";
import { Actions, Button, Hint, Page, Radio } from "../components/ui";
import { useConfirm } from "../components/Confirm";
import { useTools } from "../hooks";
import { cmd, errorText } from "../lib/tauri";
import { useApp } from "../store";

const REPO = "https://github.com/AWeebTaku/Data-Quality-Monitor";

export function Install() {
  const tools = useTools();
  const kind = useApp((s) => s.cfg.kind ?? "service");
  const setCfg = useApp((s) => s.setCfg);
  const log = useApp((s) => s.log);
  const confirm = useConfirm();
  const install = useMutation({
    mutationFn: async () => {
      const spec = kind === "service" ? "dqm[server]" : "dqm[pg]";
      const ok = await confirm({ title: "Install the programs", command: `uv tool install --force "${spec} @ git+${REPO}"\nuv tool update-shell`, hint: "Downloads from GitHub. Needs uv and git, and internet access." });
      if (ok) await cmd.installTool(kind);
    },
    onError: (e) => log("install", "Error: " + errorText(e)),
  });
  const t = tools.data;
  return (
    <Page title="Install" intro="Downloads the Data Quality Monitor programs from GitHub with uv." channel="install">
      <fieldset className="mb-3.5 min-w-0">
        <legend className="mb-1.5 text-[12.5px] text-mute">What is this computer for?</legend>
        <Radio name="kind" value="service" current={kind} onChange={(v) => setCfg({ kind: v })} title="Everything">The service, its scheduler, and the <code>dqm</code> command-line tool.</Radio>
        <Radio name="kind" value="cli" current={kind} onChange={(v) => setCfg({ kind: v })} title="The command-line tool only">A computer that just runs checks and reports to another server. Skips the database and service pages.</Radio>
      </fieldset>
      {t && <Hint>{t.clone
        ? "You are running from a clone of the repository. The programs run from it, so installing is optional and only adds the commands to your PATH."
        : `Service: ${t.service ? "installed" : "not installed"}. Command-line tool: ${t.cli ? "installed" + (t.cli_on_path ? "" : ", open a new terminal to use it") : "not installed"}.`}</Hint>}
      <Actions><Button icon={<DownloadSimple size={18} />} disabled={install.isPending} onClick={() => install.mutate()}>Install</Button></Actions>
    </Page>
  );
}
