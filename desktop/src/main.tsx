import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App";
import { cmd, errorText } from "./lib/tauri";
import { useApp } from "./store";

// Load the machine's facts, the remembered config and the saved settings once, then show the app.
async function boot() {
  const root = createRoot(document.getElementById("root")!);
  try {
    const [sys, cfg, settings] = await Promise.all([cmd.systemInfo(), cmd.getCfg(), cmd.loadSettings()]);
    useApp.getState().init(sys, cfg ?? {}, settings);
    root.render(<StrictMode><App /></StrictMode>);
  } catch (e) {
    root.render(<p className="p-8 text-bad">Could not start: {errorText(e)}. Run this inside the Data Quality Monitor desktop app.</p>);
  }
}
void boot();
