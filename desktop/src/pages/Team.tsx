import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Copy } from "@phosphor-icons/react";
import { Button, Field, Grid, Hint, Page, TextInput, inputClass } from "../components/ui";
import { cmd, errorText } from "../lib/tauri";
import { copyText } from "../lib/clipboard";
import { useApp } from "../store";

export function Team() {
  const s = useApp((st) => st.settings);
  const setCfg = useApp((st) => st.setCfg);
  const log = useApp((st) => st.log);
  const [name, setName] = useState("My team");
  const [shown, setShown] = useState("");   // the key is displayed once, only in this session
  const create = useMutation({
    mutationFn: () => cmd.createTeam(s, name),
    onSuccess: (key) => { setShown(key); setCfg({ key }); log("team", "Team created. The key is remembered for this computer. Copy it now: it is not shown again."); },
    onError: (e) => log("team", "Error: " + errorText(e)),
  });
  return (
    <Page title="Team and key" intro="A team owns datasets. Its API key signs in the Datasets page, runners and the web view." channel="team">
      <Grid>
        <Field label="Team name"><TextInput value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <div className="self-end"><Button disabled={create.isPending} onClick={() => create.mutate()}>Create team</Button></div>
      </Grid>
      <label htmlFor="apikey" className="text-[12.5px] text-mute">API key</label>
      <span className="flex items-center gap-1.5">
        <input id="apikey" readOnly value={shown} placeholder="Shown here once" className={`${inputClass} min-w-0 flex-1`} />
        <Button variant="ghost" className="mt-1 px-2" aria-label="Copy the key" disabled={!shown} onClick={async () => log("team", (await copyText(shown)) ? "Copied to the clipboard." : "Could not copy.")}><Copy size={18} /></Button>
      </span>
      <Hint>Shown once, and only its hash is stored. The app remembers it for this computer. Copy it for runners on other machines.</Hint>
    </Page>
  );
}
