import { useNavigate } from "react-router";
import { ArrowRight } from "@phosphor-icons/react";
import { Button, Page, Pill, Row, Rows } from "../components/ui";
import { useSetupStatus } from "../hooks";

type Status = ReturnType<typeof useSetupStatus>;
const STEPS: { to: string; title: string; note: string; key: keyof Status; svc: boolean }[] = [
  { to: "/requirements", title: "Requirements", note: "uv, git and PostgreSQL are present", key: "requirements", svc: false },
  { to: "/install", title: "Install", note: "The programs are downloaded", key: "install", svc: false },
  { to: "/database", title: "Database", note: "The database and user exist and accept the password", key: "database", svc: true },
  { to: "/settings", title: "Settings", note: "The secret key and ports are saved", key: "settings", svc: true },
  { to: "/team", title: "Team and key", note: "You have a team and its API key", key: "team", svc: true },
  { to: "/service", title: "Service", note: "The service and its scheduler are running", key: "service", svc: true },
];

export function Overview() {
  const status = useSetupStatus();
  const go = useNavigate();
  const cliOnly = status.kind === "cli";
  const rows = STEPS.filter((s) => !(cliOnly && s.svc));
  const todo = rows.find((r) => status[r.key] !== true);
  return (
    <Page title="Overview" intro="Where you are in setting up, and what to do next." channel="overview">
      <div className={`mb-5.5 rounded-lg border px-5 py-4.5 ${todo ? "border-accent bg-tint" : "border-good bg-tint"}`}>
        {todo ? (<>
          <h2 className="text-base font-semibold">Next: {todo.title}</h2>
          <p className="mb-3 mt-1 text-mute">{todo.note} once this is done.</p>
          <Button onClick={() => go(todo.to)}>Open {todo.title}<ArrowRight size={18} /></Button>
        </>) : (<>
          <h2 className="text-base font-semibold">Everything is set up</h2>
          <p className="mb-3 mt-1 text-mute">{cliOnly ? "The command-line tool is installed." : "The service is running."}</p>
          <Button onClick={() => go(cliOnly ? "/cli" : "/datasets")}>{cliOnly ? "Open the command line" : "Open Datasets"}<ArrowRight size={18} /></Button>
        </>)}
      </div>
      <Rows>
        {rows.map((r) => {
          const v = status[r.key];
          return (
            <Row key={r.to} title={r.title} note={r.note} state={v === true ? <Pill tone="ok">Done</Pill> : v === null ? <Pill>Checking</Pill> : <Pill tone="bad">Not yet</Pill>}>
              <Button variant="ghost" onClick={() => go(r.to)}>Open</Button>
            </Row>
          );
        })}
      </Rows>
    </Page>
  );
}
