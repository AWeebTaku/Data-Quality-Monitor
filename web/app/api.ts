// Server-side only: pages fetch the API directly, so the browser never talks to it and never sees the key
// (it lives in an httpOnly cookie that only this server reads).
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";

const API = process.env.DQM_API ?? "http://localhost:8000";
// Without a timeout one stalled API call hangs the page (or the sign-in form) for ever. Uploads can legitimately take longer.
const TIMEOUT_MS = Number(process.env.DQM_API_TIMEOUT_MS ?? 15000);
export const UPLOAD_TIMEOUT_MS = 120000;
const UNREACHABLE = "The service did not answer in time, or could not be reached. Nothing was changed; try again in a moment.";
export const KEY_COOKIE = "dqm_key";
export type Dataset = { id: number; name: string; pg: boolean; at: string | null; issues: string[] | null; error: string | null; rows: number | null; sampled: boolean | null; overdue: boolean; expect_every_minutes: number | null };
export type Run = { id: number; at: string; issues: string[]; error: string | null; rows: number | null; sampled: boolean | null; estimated_rows: number | null; max_null_rate: number | null };

// The API sees every dashboard request coming from this server. Pass along the address our own reverse proxy recorded for the visitor
// (when there is one) so the API can rate-limit visitors separately; set DQM_TRUST_FORWARDED=1 on the API to use it.
async function visitor(): Promise<Record<string, string>> {
  const xff = (await headers()).get("x-forwarded-for");
  return xff ? { "X-Forwarded-For": xff } : {};
}

async function call(path: string, init: RequestInit = {}, key?: string, timeoutMs = TIMEOUT_MS) {
  key ??= (await cookies()).get(KEY_COOKIE)?.value ?? "";
  return fetch(API + path, { cache: "no-store", signal: AbortSignal.timeout(timeoutMs), ...init, headers: { ...init.headers, ...(await visitor()), Authorization: `Bearer ${key}` } });
}

export const get = async <T,>(path: string): Promise<T> => {
  const r = await call(path);
  if (r.status === 401) redirect("/login");
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
};

// Turns the API's error body (FastAPI 422 list or {detail: string}) into one readable line.
export async function send(path: string, init: RequestInit, key?: string, timeoutMs?: number): Promise<{ ok: true; data: any } | { ok: false; error: string; status: number }> {
  let r: Response;
  try { r = await call(path, init, key, timeoutMs); } catch { return { ok: false, error: UNREACHABLE, status: 503 }; }
  if (r.ok) return { ok: true, data: r.status === 204 ? null : await r.json() };
  const d = (await r.json().catch(() => ({})))?.detail;
  const msg = Array.isArray(d) ? d.map((e: any) => `${e.loc?.slice(1).join(".")}: ${e.msg}`).join("; ") : d ?? `HTTP ${r.status}`;
  return { ok: false, error: msg, status: r.status };
}

// Is this a valid team key? "unavailable" is kept apart from "rejected": a stalled service must not read as a wrong key.
export async function checkKey(key: string): Promise<"ok" | "rejected" | "unavailable"> {
  try {
    const r = await call("/datasets", {}, key);
    return r.ok ? "ok" : r.status === 401 ? "rejected" : "unavailable";
  } catch { return "unavailable"; }
}

// Calls that need no team key: the owner of an email address uses them from the links in our emails.
export async function publicPost(path: string, body: unknown): Promise<{ ok: true; data: any } | { ok: false; error: string }> {
  let r: Response;
  try { r = await fetch(API + path, { method: "POST", cache: "no-store", signal: AbortSignal.timeout(TIMEOUT_MS), headers: { "Content-Type": "application/json", ...(await visitor()) }, body: JSON.stringify(body) }); }
  catch { return { ok: false, error: UNREACHABLE }; }
  if (r.ok) return { ok: true, data: await r.json() };
  const d = (await r.json().catch(() => ({})))?.detail;
  return { ok: false, error: typeof d === "string" ? d : `HTTP ${r.status}` };
}
