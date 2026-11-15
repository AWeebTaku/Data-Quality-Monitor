"use server";
import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { UPLOAD_TIMEOUT_MS, publicPost, send } from "./api";
import { toPayload } from "./payload";

// What the user typed, minus the connection string, so a failed submit can refill the form without echoing the secret.
const typed = (f: FormData) => Object.fromEntries([...f.entries()].filter(([k, v]) => k !== "pg_dsn" && typeof v === "string")) as Record<string, string>;

export async function createDataset(_: unknown, f: FormData) {
  const p = toPayload(f);
  if ("error" in p) return { ...p, values: typed(f) };
  const r = await send("/datasets", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p.body) });
  if (!r.ok) return { error: r.error, values: typed(f) };
  redirect(`/d/${r.data.id}`);
}

export async function runNow(id: number) {
  await send(`/datasets/${id}/run`, { method: "POST" });
  revalidatePath(`/d/${id}`);
}

export async function upload(id: number, _: unknown, f: FormData) {
  const file = f.get("file");
  if (!(file instanceof File) || !file.size) return { error: "Choose a CSV or Parquet file." };
  const r = await send(`/datasets/${id}/upload`, { method: "POST", body: f }, undefined, UPLOAD_TIMEOUT_MS);
  if (!r.ok) return { error: r.error };
  revalidatePath(`/d/${id}`);
  return null;
}

export async function updateDataset(id: number, _: unknown, f: FormData) {
  const p = toPayload(f, true);
  if ("error" in p) return { ...p, values: typed(f) };
  const r = await send(`/datasets/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p.body) });
  if (!r.ok) return { error: r.error, values: typed(f) };
  redirect(`/d/${id}`);
}

export async function deleteDataset(id: number) {
  await send(`/datasets/${id}`, { method: "DELETE" });
  redirect("/");
}

export async function resetHistory(id: number) {
  await send(`/datasets/${id}/runs`, { method: "DELETE" });
  revalidatePath(`/d/${id}`);
}

// Plans only, reads no rows. `limit` is the form's current (unsaved) value, so you can try numbers before saving.
export async function estimateCost(id: number, limit: string) {
  const r = await send(`/datasets/${id}/cost${limit ? `?row_limit=${encodeURIComponent(limit)}` : ""}`, {});
  return r.ok ? { data: r.data as Cost } : { error: r.error };
}

type Scenario = { rows: number; bytes: number; seconds: number | null; over_timeout: boolean };
export type Cost = {
  estimated_rows: number; from_stats: boolean; table_bytes: number | null; limit: number; sampled: boolean; timeout_seconds: number;
  at_limit: Scenario; full: Scenario & { fits_row_limit: boolean }; based_on: { rows: number; seconds: number } | null;
};

export async function optIn(kind: "confirm" | "unsubscribe", _: unknown, f: FormData) {
  const r = await publicPost(`/alerts/${kind}`, { token: String(f.get("token") ?? "") });
  return r.ok ? { email: r.data.email as string } : { error: r.error };
}

export async function resendConfirmation(id: number) {
  const r = await send(`/datasets/${id}/alert-email/confirmation`, { method: "POST" });
  return r.ok ? { sent: r.data.sent as boolean, status: r.data.status as string } : { error: r.error };
}
