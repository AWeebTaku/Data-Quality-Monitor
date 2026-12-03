import { useMutation } from "@tanstack/react-query";
import { Copy } from "@phosphor-icons/react";
import { Actions, Button, Check, Field, Grid, Hint, Page, TextInput, inputClass } from "../components/ui";
import { cmd, errorText } from "../lib/tauri";
import { copyText } from "../lib/clipboard";
import { useApp } from "../store";

export function Settings() {
  const s = useApp((st) => st.settings);
  const set = useApp((st) => st.setSettings);
  const sys = useApp((st) => st.sys);
  const log = useApp((st) => st.log);
  const save = useMutation({ mutationFn: () => cmd.saveSettings(s), onSuccess: (m) => log("settings", m), onError: (e) => log("settings", "Error: " + errorText(e)) });
  const gen = useMutation({ mutationFn: cmd.genSecret, onSuccess: (secret) => set({ secret }) });
  return (
    <Page title="Settings" intro={<>Saved to a <code>.env</code> file that only you can read. The service and its tools read it at start.</>} channel="settings">
      <div className="mb-4">
        <label htmlFor="secret" className="text-[12.5px] text-mute">Secret key</label>
        <span className="flex items-center gap-1.5">
          <input id="secret" className={`${inputClass} min-w-0 flex-1`} value={s.secret} placeholder="Click Generate" onChange={(e) => set({ secret: e.target.value })} />
          <Button variant="ghost" className="mt-1" onClick={() => gen.mutate()}>Generate</Button>
          <Button variant="ghost" className="mt-1 px-2" aria-label="Copy the key" onClick={async () => log("settings", (await copyText(s.secret)) ? "Copied to the clipboard." : "Could not copy. Select the key and press Ctrl+C.")}><Copy size={18} /></Button>
        </span>
        <Hint warn>Back this key up. It encrypts the connection strings your teams store; without it they cannot be read back.</Hint>
      </div>
      <Grid>
        <Field label="Service port"><TextInput type="number" value={s.api_port} onChange={(e) => set({ api_port: Number(e.target.value) || 8000 })} /></Field>
        <Field label="Web check-up port"><TextInput type="number" value={s.web_port} onChange={(e) => set({ web_port: Number(e.target.value) || 3000 })} /></Field>
      </Grid>
      <Check checked={s.private_sources} onChange={(v) => set({ private_sources: v })} hint="Leave off on a public service.">Let datasets read databases on this machine or my network</Check>
      <Check checked={s.verify} onChange={(v) => set({ verify: v })} hint="Needs a mail server. Leave off to try things out.">Ask alert-email recipients to confirm first</Check>
      <Hint>Settings file: {sys?.workdir}/.env</Hint>
      <Actions><Button disabled={save.isPending} onClick={() => save.mutate()}>Save settings</Button></Actions>
    </Page>
  );
}
