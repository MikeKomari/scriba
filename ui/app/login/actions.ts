"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { COOKIE, MAX_AGE_S, newSession, passwordMatches } from "@/lib/session";

export async function login(_: string | null, form: FormData): Promise<string | null> {
  const password = String(form.get("password") ?? "");
  if (!passwordMatches(password)) {
    // Accepting no lockout because v1 is a single local user; the delay slows guessing.
    await new Promise((r) => setTimeout(r, 800));
    return "Wrong password.";
  }
  const token = newSession();
  if (!token) return "Sign-in is not configured: set ADMIN_PASSWORD and API_TOKEN.";
  (await cookies()).set(COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.COOKIE_SECURE === "true",
    path: "/",
    maxAge: MAX_AGE_S,
  });
  redirect("/");
}

export async function logout(): Promise<void> {
  (await cookies()).delete(COOKIE);
  redirect("/login");
}
