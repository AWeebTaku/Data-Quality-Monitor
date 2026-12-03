import { describe, expect, it } from "vitest";
import { emptyFields, randomText, rulesText, toPayload } from "./dataset";

const base = { ...emptyFields(), name: "orders" };

describe("toPayload", () => {
  it("turns blanks into nulls and splits key columns", () => {
    const p = toPayload({ ...base, key: "order_id, line_no", row_limit: "5000", max_age_hours: "24", ts_col: "created_at" }, false);
    expect(p).toMatchObject({ name: "orders", pg_dsn: null, key: ["order_id", "line_no"], row_limit: 5000, max_age_hours: 24, rules: [] });
  });
  it("omits row_limit when empty so the API default applies", () => {
    expect("row_limit" in toPayload(base, false)).toBe(false);
  });
  it("requires a name", () => {
    expect(() => toPayload(emptyFields(), false)).toThrow("Name is required.");
  });
  it("needs both a connection string and a table when creating", () => {
    expect(() => toPayload({ ...base, pg_table: "public.t" }, false)).toThrow(/needs both/);
    expect(() => toPayload({ ...base, pg_dsn: "postgresql://x" }, false)).toThrow(/needs both/);
  });
  it("allows a blank connection string when editing (keeps the stored one)", () => {
    expect(toPayload({ ...base, pg_table: "public.t" }, true).pg_dsn).toBeNull();
  });
  it("parses rules and rejects bad JSON or non-lists", () => {
    expect(toPayload({ ...base, rules: '[{"col":"fare","min":0}]' }, false).rules).toEqual([{ col: "fare", min: 0 }]);
    expect(() => toPayload({ ...base, rules: "{" }, false)).toThrow(/not valid JSON/);
    expect(() => toPayload({ ...base, rules: '{"col":"x"}' }, false)).toThrow(/JSON list/);
  });
  it("expecting runs needs an alert email", () => {
    expect(() => toPayload({ ...base, expect_every_minutes: "60" }, false)).toThrow(/alert email/);
  });
});

describe("helpers", () => {
  it("rulesText hides empty fields and the default max_rate", () => {
    expect(rulesText([{ col: "a", min: 0, max: null, allowed: null, regex: null, max_rate: 0 }])).toBe(JSON.stringify([{ col: "a", min: 0 }], null, 1));
    expect(rulesText([])).toBe("");
  });
  it("randomText has the length asked for and avoids look-alike characters", () => {
    const t = randomText(40);
    expect(t).toHaveLength(40);
    expect(t).not.toMatch(/[0OIl1]/);
  });
});
