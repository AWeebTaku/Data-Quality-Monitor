// Form fields -> POST /datasets body. Pure, so it can be run without a browser. Returns {error} on bad input.
export function toPayload(f: FormData, editing = false): { body: object } | { error: string } {
  const s = (k: string) => String(f.get(k) ?? "").trim();
  if (!s("name")) return { error: "Name is required." };
  // when editing, a blank connection string means "keep the stored one"
  if (!editing && !!s("pg_dsn") !== !!s("pg_table")) return { error: "A PostgreSQL source needs both a connection string and a table." };
  let rules: unknown = [];
  if (s("rules")) {
    try { rules = JSON.parse(s("rules")); } catch (e) { return { error: "Rules are not valid JSON: " + (e as Error).message }; }
    if (!Array.isArray(rules)) return { error: "Rules must be a JSON list, e.g. [{\"col\":\"fare\",\"min\":0}]." };
  }
  if (s("expect_every_minutes") && !s("alert_email")) return { error: "Expecting regular runs needs an alert email." };
  const num = (k: string) => (s(k) ? Number(s(k)) : null);
  return { body: {
    name: s("name"), pg_dsn: s("pg_dsn") || null, pg_table: s("pg_table") || null, interval_minutes: num("interval_minutes"),
    alert_email: s("alert_email") || null, key: s("key") ? s("key").split(",").map(x => x.trim()) : null,
    ts_col: s("ts_col") || null, ...(s("row_limit") ? { row_limit: Number(s("row_limit")) } : {}), expect_every_minutes: num("expect_every_minutes"), max_age_hours: num("max_age_hours"), rules } };
}
