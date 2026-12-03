import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/tauri", () => ({
  cmd: {
    prereqs: vi.fn(), toolStatus: vi.fn(), runningServices: vi.fn(), testDb: vi.fn(), setCfg: vi.fn().mockResolvedValue(undefined),
  },
}));
import { cmd } from "../lib/tauri";
import { Overview } from "./Overview";
import { defaultSettings, useApp } from "../store";

const mounted = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><Overview /></MemoryRouter>
  </QueryClientProvider>,
);

beforeEach(() => { vi.clearAllMocks(); useApp.setState({ cfg: {}, settings: defaultSettings }); });

describe("Overview", () => {
  it("points at Requirements while something required is missing", async () => {
    vi.mocked(cmd.prereqs).mockResolvedValue([{ id: "postgres", label: "PostgreSQL", ok: false, required: true, detail: "not found" }]);
    vi.mocked(cmd.toolStatus).mockResolvedValue({ service: false, cli: false, cli_on_path: false, clone: false });
    vi.mocked(cmd.runningServices).mockResolvedValue([]);
    mounted();
    expect(await screen.findByText("Next: Requirements")).toBeTruthy();
  });
  it("hides the service steps for a command-line-only machine and finishes when the tool is installed", async () => {
    useApp.setState({ cfg: { kind: "cli" } });
    vi.mocked(cmd.prereqs).mockResolvedValue([{ id: "uv", label: "uv", ok: true, required: true, detail: "found" }]);
    vi.mocked(cmd.toolStatus).mockResolvedValue({ service: false, cli: true, cli_on_path: true, clone: false });
    vi.mocked(cmd.runningServices).mockResolvedValue([]);
    mounted();
    await waitFor(() => expect(screen.getByText("Everything is set up")).toBeTruthy());
    expect(screen.queryByText("Database")).toBeNull();
    expect(screen.getByText("Open the command line")).toBeTruthy();
  });
});
