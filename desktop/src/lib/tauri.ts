// One typed wrapper per Rust command, so components never spell a command name or argument.
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import type { Cfg, Prereq, Profile, Settings, SystemInfo, ToolStatus } from "./types";

export const cmd = {
  systemInfo: () => invoke<SystemInfo>("system_info"),
  prereqs: () => invoke<Prereq[]>("prereqs"),
  installPreview: (id: string, adminPassword: string) => invoke<string>("install_preview", { id, adminPassword }),
  runInstall: (id: string, adminPassword: string) => invoke<void>("run_install", { id, adminPassword }),
  toolStatus: () => invoke<ToolStatus>("tool_status"),
  installTool: (kind: "service" | "cli") => invoke<void>("install_tool", { kind }),
  cliHelp: () => invoke<string>("cli_help"),
  genSecret: () => invoke<string>("gen_secret"),
  loadSettings: () => invoke<Settings>("load_settings"),
  saveSettings: (s: Settings) => invoke<string>("save_settings", { s }),
  testDb: (s: Settings) => invoke<string>("test_db", { s }),
  createDb: (s: Settings, adminUser: string, adminPassword: string) => invoke<string>("create_db", { s, adminUser, adminPassword }),
  createTeam: (s: Settings, name: string) => invoke<string>("create_team", { s, name }),
  startService: (name: string, apiPort: number, webPort: number) => invoke<void>("start_service", { name, apiPort, webPort }),
  stopService: (name: string) => invoke<void>("stop_service", { name }),
  runningServices: () => invoke<string[]>("running_services"),
  openDashboard: (webPort: number) => invoke<void>("open_dashboard", { webPort }),
  startViewer: (port: number, share: boolean, code: string, apiPort: number) => invoke<string[]>("start_viewer", { port, share, code, apiPort }),
  stopViewer: () => invoke<void>("stop_viewer"),
  viewerStatus: () => invoke<string[] | null>("viewer_status"),
  api: <T>(port: number, key: string, method: string, path: string, body?: unknown) =>
    invoke<T>("api", { port, key, method, path, body: body ?? null }),
  apiUpload: (port: number, key: string, id: number, path: string) => invoke<unknown>("api_upload", { port, key, id, path }),
  getCfg: () => invoke<Cfg | null>("get_cfg"),
  setCfg: (v: Cfg) => invoke<void>("set_cfg", { v }),
  listProfiles: () => invoke<Record<string, Profile>>("list_profiles"),
  saveProfile: (name: string, p: Profile) => invoke<string>("save_profile", { name, p }),
  deleteProfile: (name: string) => invoke<void>("delete_profile", { name }),
  runRunner: (p: Profile, dry: boolean) => invoke<void>("run_runner", { p, dry }),
  setSchedule: (name: string, minutes: number | null) => invoke<string>("set_schedule", { name, minutes }),
};

export const onEvent = <T>(name: string, fn: (payload: T) => void): Promise<UnlistenFn> => listen<T>(name, (e) => fn(e.payload));

export const errorText = (e: unknown): string => (typeof e === "string" ? e : e instanceof Error ? e.message : JSON.stringify(e));
