import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./lib/tauri", () => ({ cmd: { setCfg: vi.fn().mockResolvedValue(undefined) } }));
import { cmd } from "./lib/tauri";
import { routeLog, useApp } from "./store";

beforeEach(() => { useApp.setState({ logs: { ...useApp.getState().logs, install: [], requirements: [], service: [], runner: [], overview: [] }, cfg: {} }); vi.clearAllMocks(); });

describe("routeLog", () => {
  it("sends installer lines to both pages that show them", () => {
    routeLog("[install] downloading", useApp.getState().log);
    expect(useApp.getState().logs.requirements).toEqual(["downloading"]);
    expect(useApp.getState().logs.install).toEqual(["downloading"]);
  });
  it("sends service and runner lines to their own page", () => {
    routeLog("[API] started", useApp.getState().log);
    routeLog("[runner] done", useApp.getState().log);
    expect(useApp.getState().logs.service).toEqual(["started"]);
    expect(useApp.getState().logs.runner).toEqual(["done"]);
  });
  it("puts anything else on the overview", () => {
    routeLog("something unlabelled", useApp.getState().log);
    expect(useApp.getState().logs.overview).toEqual(["something unlabelled"]);
  });
});

describe("store", () => {
  it("keeps only the newest 500 lines per page", () => {
    for (let i = 0; i < 520; i++) useApp.getState().log("service", `line ${i}`);
    const lines = useApp.getState().logs.service;
    expect(lines).toHaveLength(500);
    expect(lines[0]).toBe("line 20");
  });
  it("persists the config whenever it changes", () => {
    useApp.getState().setCfg({ key: "dqm_abc" });
    useApp.getState().setCfg({ kind: "cli" });
    expect(useApp.getState().cfg).toEqual({ key: "dqm_abc", kind: "cli" });
    expect(cmd.setCfg).toHaveBeenLastCalledWith({ key: "dqm_abc", kind: "cli" });
  });
  it("clears one page without touching the others", () => {
    useApp.getState().log("service", "a"); useApp.getState().log("runner", "b");
    useApp.getState().clear("service");
    expect(useApp.getState().logs.service).toEqual([]);
    expect(useApp.getState().logs.runner).toEqual(["b"]);
  });
});
