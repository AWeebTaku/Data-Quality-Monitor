import { create } from "zustand";
import { cmd } from "./lib/tauri";
import { CHANNELS, type Cfg, type Channel, type Settings, type SystemInfo } from "./lib/types";

interface AppState {
  sys: SystemInfo | null;
  cfg: Cfg;
  settings: Settings;
  adminPassword: string;
  runnerBusy: boolean;
  logs: Record<Channel, string[]>;
  init: (sys: SystemInfo, cfg: Cfg, settings: Settings) => void;
  setCfg: (patch: Partial<Cfg>) => void;
  setSettings: (patch: Partial<Settings>) => void;
  setAdminPassword: (v: string) => void;
  setRunnerBusy: (v: boolean) => void;
  log: (channel: Channel, text: string) => void;
  clear: (channel: Channel) => void;
}

const emptyLogs = () => Object.fromEntries(CHANNELS.map((c) => [c, [] as string[]])) as Record<Channel, string[]>;
export const defaultSettings: Settings = {
  host: "localhost", port: 5432, user: "dqm", password: "", name: "dqm", secret: "", private_sources: true, verify: false, web_port: 3000, api_port: 8000,
};

export const useApp = create<AppState>((set, get) => ({
  sys: null,
  cfg: {},
  settings: defaultSettings,
  adminPassword: "",
  runnerBusy: false,
  logs: emptyLogs(),
  init: (sys, cfg, settings) => set({ sys, cfg, settings }),
  setCfg: (patch) => {
    const cfg = { ...get().cfg, ...patch };
    set({ cfg });
    void cmd.setCfg(cfg).catch((e) => get().log("overview", "Error: " + String(e)));  // remembered for the next start, readable only by you
  },
  setSettings: (patch) => set({ settings: { ...get().settings, ...patch } }),
  setAdminPassword: (adminPassword) => set({ adminPassword }),
  setRunnerBusy: (runnerBusy) => set({ runnerBusy }),
  log: (channel, text) => set({ logs: { ...get().logs, [channel]: [...get().logs[channel], ...text.split("\n")].slice(-500) } }),
  clear: (channel) => set({ logs: { ...get().logs, [channel]: [] } }),
}));

// Lines printed by the Rust side look like "[label] text"; each label belongs to a page.
const ROUTE: Record<string, Channel[]> = {
  install: ["requirements", "install"], API: ["service"], Worker: ["service"], Dashboard: ["service"], runner: ["runner"],
};
export function routeLog(line: string, log: AppState["log"]) {
  const m = /^\[([^\]]+)\] ([\s\S]*)$/.exec(line);
  (ROUTE[m?.[1] ?? ""] ?? ["overview"]).forEach((c) => log(c, m ? m[2] : line));
}
