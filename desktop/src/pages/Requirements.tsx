import { useMutation } from "@tanstack/react-query";
import { ArrowClockwise } from "@phosphor-icons/react";
import { Actions, Button, Hint, Page, Pill, Row, Rows } from "../components/ui";
import { useConfirm } from "../components/Confirm";
import { usePrereqs } from "../hooks";
import { cmd, errorText } from "../lib/tauri";
import { useApp } from "../store";

const INSTALLABLE = ["uv", "git", "postgres", "pg-start"];
const FRIENDLY: Record<string, string> = { uv: "Install uv", git: "Install git", postgres: "Install PostgreSQL", "pg-start": "Start PostgreSQL" };

export function Requirements() {
  const prereqs = usePrereqs();
  const sys = useApp((s) => s.sys);
  const adminPassword = useApp((s) => s.adminPassword);
  const log = useApp((s) => s.log);
  const confirm = useConfirm();
  const install = useMutation({
    mutationFn: async (id: string) => {
      const command = await cmd.installPreview(id, adminPassword);
      const hint = sys?.os === "linux" && command.startsWith("pkexec") ? "Your computer will ask for your password." : "";
      if (await confirm({ title: FRIENDLY[id], command, hint })) await cmd.runInstall(id, adminPassword);
    },
    onError: (e) => log("requirements", "Error: " + errorText(e)),
  });
  const pm = sys?.package_manager;
  return (
    <Page title="Requirements" intro="What this computer needs before the service can be installed and run." channel="requirements">
      <Hint>This computer runs {sys?.os}{pm ? `, and installs use ${pm}` : sys?.os === "linux" ? ". The distribution is not recognised, so installs show the command to run yourself" : ""}.</Hint>
      <div className="mt-3"><Rows>
        {prereqs.data?.map((p) => (
          <Row key={p.id} title={p.label} note={p.detail}
            state={<Pill tone={p.ok ? "ok" : p.required ? "bad" : undefined}>{p.ok ? "Ready" : p.required ? "Missing" : "Optional"}</Pill>}>
            {!p.ok && INSTALLABLE.includes(p.id) && <Button disabled={install.isPending} onClick={() => install.mutate(p.id)}>{FRIENDLY[p.id]}</Button>}
          </Row>
        ))}
      </Rows></div>
      <Actions><Button variant="ghost" icon={<ArrowClockwise size={18} />} onClick={() => void prereqs.refetch()}>Check again</Button></Actions>
      {sys?.clone && <Hint>Running from a clone at {sys.clone}. Settings are saved there.</Hint>}
    </Page>
  );
}
