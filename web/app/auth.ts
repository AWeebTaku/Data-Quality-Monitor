"use server";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { KEY_COOKIE, checkKey } from "./api";

export async function login(_: { error?: string } | null, f: FormData) {
  const key = String(f.get("key") ?? "").trim();
  const verdict = key ? await checkKey(key) : "rejected";
  if (verdict === "unavailable") return { error: "The service did not answer, so the key could not be checked. Try again in a moment." };
  if (verdict !== "ok") return { error: "That API key was not accepted." };
  (await cookies()).set(KEY_COOKIE, key, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 60 * 60 * 24 * 30 });
  redirect("/");
}

export async function logout() {
  (await cookies()).delete(KEY_COOKIE);
  redirect("/login");
}
