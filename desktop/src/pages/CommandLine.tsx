import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { ArrowClockwise, Copy } from "@phosphor-icons/react";
import { Actions, Button, Hint, Page } from "../components/ui";
import { useTools } from "../hooks";
import { cmd } from "../lib/tauri";
import { copyText } from "../lib/clipboard";
import { useApp } from "../store";

export function CommandLine() {
  const tools = useTools();
  const go = useNavigate();
  const log = useApp((s) => s.log);
  const help = useQuery({ queryKey: ["cli-help"], queryFn: cmd.cliHelp, retry: false });
  const text = help.data ?? "Install the tool on the Install page to see its help here.";
  return (
    <Page title="Command line" intro={<>The <code>dqm</code> tool checks a file or table from a terminal. Its built-in help, exactly as <code>dqm --help</code> prints it.</>} channel="cli">
      <Hint>{tools.data?.cli ? "Installed." : "Not installed yet."}</Hint>
      <Actions>
        <Button variant="ghost" icon={<ArrowClockwise size={18} />} onClick={() => void help.refetch()}>Show help</Button>
        <Button variant="ghost" icon={<Copy size={18} />} disabled={!help.data} onClick={async () => log("cli", (await copyText(text)) ? "Copied to the clipboard." : "Could not copy.")}>Copy</Button>
        <Button variant="ghost" onClick={() => go("/install")}>Go to Install</Button>
      </Actions>
      <pre className="mt-3 overflow-auto whitespace-pre-wrap rounded-lg bg-sunk p-3.5 font-mono text-xs leading-normal">{text}</pre>
    </Page>
  );
}
