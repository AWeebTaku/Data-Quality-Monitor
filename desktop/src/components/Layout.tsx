import type { ComponentType } from "react";
import { NavLink, Outlet } from "react-router";
import { CheckCircle, Database, DownloadSimple, House, Key, ListChecks, PlayCircle, SlidersHorizontal, Table, TerminalWindow, UploadSimple, type IconProps } from "@phosphor-icons/react";
import { useSetupStatus } from "../hooks";

type Status = ReturnType<typeof useSetupStatus>;
interface Item { to: string; label: string; icon: ComponentType<IconProps>; svc?: boolean; mark?: keyof Status }
const GROUPS: { title: string; svcOnly?: boolean; items: Item[] }[] = [
  { title: "Set up", items: [
    { to: "/", label: "Overview", icon: House },
    { to: "/requirements", label: "Requirements", icon: ListChecks, mark: "requirements" },
    { to: "/install", label: "Install", icon: DownloadSimple, mark: "install" },
    { to: "/database", label: "Database", icon: Database, svc: true, mark: "database" },
    { to: "/settings", label: "Settings", icon: SlidersHorizontal, svc: true, mark: "settings" },
    { to: "/team", label: "Team and key", icon: Key, svc: true, mark: "team" },
  ] },
  { title: "Run", svcOnly: true, items: [
    { to: "/service", label: "Service", icon: PlayCircle, svc: true, mark: "service" },
    { to: "/datasets", label: "Datasets", icon: Table, svc: true },
  ] },
  { title: "Tools", items: [
    { to: "/cli", label: "Command line", icon: TerminalWindow },
    { to: "/runner", label: "Bring your own runner", icon: UploadSimple },
  ] },
];

export function Layout() {
  const status = useSetupStatus();
  const cliOnly = status.kind === "cli";
  return (
    <div className="grid h-full grid-cols-[240px_minmax(0,1fr)] max-[760px]:grid-cols-1 max-[760px]:grid-rows-[auto_1fr]">
      <aside className="overflow-auto border-r border-line bg-surface px-3 py-4.5 max-[760px]:border-b max-[760px]:border-r-0">
        <div className="flex items-center gap-2.5 px-2.5 pb-4 font-semibold tracking-tight">
          <img src="/mark.svg" alt="" width={26} height={26} className="rounded-md" />Data Quality Monitor
        </div>
        <nav aria-label="Pages" className="flex flex-col gap-0.5">
          {GROUPS.filter((g) => !(cliOnly && g.svcOnly)).map((g) => (
            <div key={g.title} className="flex flex-col gap-0.5">
              <p className="mx-2.5 mb-1 mt-4 text-xs text-mute">{g.title}</p>
              {g.items.filter((i) => !(cliOnly && i.svc)).map(({ to, label, icon: Icon, mark }) => {
                const done = mark ? status[mark] === true : false;
                return (
                  <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) =>
                    `flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors ${isActive ? "bg-tint font-semibold text-ink" : "text-mute hover:bg-sunk hover:text-ink"}`}>
                    <Icon size={18} />{label}
                    {done && <CheckCircle size={18} weight="regular" className="ml-auto text-good" aria-label="Done" />}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>
      </aside>
      <main className="overflow-auto px-10 pb-12 pt-7.5 max-[760px]:px-4"><Outlet /></main>
    </div>
  );
}
