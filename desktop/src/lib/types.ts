export type Channel = "overview" | "requirements" | "install" | "database" | "settings" | "team" | "service" | "datasets" | "cli" | "runner";
export const CHANNELS: Channel[] = ["overview", "requirements", "install", "database", "settings", "team", "service", "datasets", "cli", "runner"];

export interface SystemInfo { os: string; package_manager: string | null; clone: string | null; workdir: string }
export interface Prereq { id: string; label: string; ok: boolean; required: boolean; detail: string }
export interface ToolStatus { service: boolean; cli: boolean; cli_on_path: boolean; clone: boolean }

export interface Settings {
  host: string; port: number; user: string; password: string; name: string; secret: string;
  private_sources: boolean; verify: boolean; web_port: number; api_port: number;
}
export interface Profile {
  server: string; key: string; dataset: number; source: "file" | "pg"; path: string; table: string; pg_dsn: string; row_limit: number;
}
export interface ViewerCfg { port: number; share: boolean; code: string }
export interface Cfg { key?: string; kind?: "service" | "cli"; viewer?: ViewerCfg }

export interface DatasetRow {
  id: number; name: string; pg: boolean; at: string | null; rows: number | null; sampled?: boolean | null;
  issues?: string[]; error?: string | null; overdue?: boolean;
}
export interface RunRow { id: number; at: string; issues: string[]; error: string | null; rows: number | null; sampled?: boolean | null }
export interface DatasetDetail {
  name: string; pg_table?: string | null; has_dsn?: boolean; row_limit?: number; key?: string[] | null; ts_col?: string | null;
  max_age_hours?: number | null; interval_minutes?: number | null; alert_email?: string | null; expect_every_minutes?: number | null;
  rules?: Record<string, unknown>[];
}
