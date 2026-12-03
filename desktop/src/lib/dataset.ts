// Dataset form fields -> the JSON the API expects. Pure, so it is unit tested without a window.
export const DATASET_FIELDS = [
  { k: "name", label: "Name", type: "text", ph: "" },
  { k: "pg_dsn", label: "PostgreSQL connection string (use a read-only user)", type: "password", ph: "postgresql://readonly:password@host/db" },
  { k: "pg_table", label: "Table", type: "text", ph: "schema.table" },
  { k: "row_limit", label: "Most rows to read per run", type: "number", ph: "100000" },
  { k: "alert_email", label: "Alert email", type: "email", ph: "" },
  { k: "interval_minutes", label: "Run every (minutes, PostgreSQL sources only, at least 5)", type: "number", ph: "" },
  { k: "expect_every_minutes", label: "Expect a run at least every (minutes, needs an alert email)", type: "number", ph: "" },
  { k: "key", label: "Unique key columns (comma separated)", type: "text", ph: "order_id, line_no" },
  { k: "ts_col", label: "Timestamp column", type: "text", ph: "" },
  { k: "max_age_hours", label: "Stale after (hours)", type: "number", ph: "" },
] as const;

export type FieldKey = (typeof DATASET_FIELDS)[number]["k"] | "rules";
export type Fields = Record<FieldKey, string>;

export const emptyFields = (): Fields => ({
  name: "", pg_dsn: "", pg_table: "", row_limit: "", alert_email: "", interval_minutes: "", expect_every_minutes: "", key: "", ts_col: "", max_age_hours: "", rules: "",
});

export function toPayload(f: Fields, editing: boolean) {
  const s = (k: FieldKey) => f[k].trim();
  if (!s("name")) throw new Error("Name is required.");
  if (!editing && !!s("pg_dsn") !== !!s("pg_table")) throw new Error("A PostgreSQL source needs both a connection string and a table.");
  let rules: unknown[] = [];
  if (s("rules")) {
    try { rules = JSON.parse(s("rules")); } catch (e) { throw new Error("Rules are not valid JSON: " + (e as Error).message); }
    if (!Array.isArray(rules)) throw new Error("Rules must be a JSON list.");
  }
  if (s("expect_every_minutes") && !s("alert_email")) throw new Error("Expecting regular runs needs an alert email.");
  const num = (k: FieldKey) => (s(k) ? Number(s(k)) : null);
  return {
    name: s("name"), pg_dsn: s("pg_dsn") || null, pg_table: s("pg_table") || null, interval_minutes: num("interval_minutes"),
    alert_email: s("alert_email") || null, key: s("key") ? s("key").split(",").map((x) => x.trim()) : null, ts_col: s("ts_col") || null,
    ...(s("row_limit") ? { row_limit: Number(s("row_limit")) } : {}), expect_every_minutes: num("expect_every_minutes"), max_age_hours: num("max_age_hours"), rules,
  };
}

// Stored rules carry empty fields; show only what was set.
export const rulesText = (rules?: Record<string, unknown>[]) =>
  rules?.length ? JSON.stringify(rules.map((r) => Object.fromEntries(Object.entries(r).filter(([k, v]) => v !== null && !(k === "max_rate" && v === 0)))), null, 1) : "";

export const randomText = (n: number) =>
  Array.from(crypto.getRandomValues(new Uint8Array(n)), (b) => "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"[b % 56]).join("");
