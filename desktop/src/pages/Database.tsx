import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Actions, Button, Field, Grid, Hint, Page, SecretInput, TextInput } from "../components/ui";
import { cmd, errorText } from "../lib/tauri";
import { randomText } from "../lib/dataset";
import { useApp } from "../store";

export function Database() {
  const s = useApp((st) => st.settings);
  const set = useApp((st) => st.setSettings);
  const adminPassword = useApp((st) => st.adminPassword);
  const setAdminPassword = useApp((st) => st.setAdminPassword);
  const log = useApp((st) => st.log);
  const qc = useQueryClient();
  const [adminUser, setAdminUser] = useState("postgres");
  const done = (extra = "") => (m: string) => { log("database", m + extra); void qc.invalidateQueries({ queryKey: ["db"] }); };
  const fail = (e: unknown) => log("database", "Error: " + errorText(e));
  const test = useMutation({ mutationFn: () => cmd.testDb(s), onSuccess: done(), onError: fail });
  const create = useMutation({ mutationFn: () => cmd.createDb(s, adminUser.trim(), adminPassword), onSuccess: done(" Next: Settings."), onError: fail });
  return (
    <Page title="Database" intro="The PostgreSQL database and user the service keeps its data in." channel="database">
      <Grid>
        <Field label="Server"><TextInput value={s.host} onChange={(e) => set({ host: e.target.value })} /></Field>
        <Field label="Port"><TextInput type="number" value={s.port} onChange={(e) => set({ port: Number(e.target.value) || 5432 })} /></Field>
        <Field label="Database name"><TextInput value={s.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label="Database user"><TextInput value={s.user} onChange={(e) => set({ user: e.target.value })} /></Field>
        <Field label="Password for that user" className="col-span-full">
          <SecretInput value={s.password} placeholder="Choose one or generate one" onChange={(e) => set({ password: e.target.value })}
            extra={<Button variant="ghost" type="button" onClick={() => set({ password: randomText(20) })}>Generate</Button>} />
        </Field>
      </Grid>
      <details className="my-1.5 mb-3">
        <summary className="cursor-pointer rounded py-1 text-[12.5px] text-mute">PostgreSQL administrator login</summary>
        <Grid>
          <Field label="Admin user"><TextInput value={adminUser} onChange={(e) => setAdminUser(e.target.value)} /></Field>
          <Field label="Admin password"><SecretInput value={adminPassword} onChange={(e) => setAdminPassword(e.target.value)} /></Field>
        </Grid>
        <Hint>Leave the password empty on Linux and macOS: the app uses the PostgreSQL system account and asks for your computer password. On Windows, enter the password you set for the <code>postgres</code> user.</Hint>
      </details>
      <Actions>
        <Button disabled={create.isPending} onClick={() => create.mutate()}>Create database and user</Button>
        <Button variant="ghost" disabled={test.isPending} onClick={() => test.mutate()}>Test connection</Button>
      </Actions>
    </Page>
  );
}
