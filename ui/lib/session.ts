// Single-user session: a signed, expiring cookie. Server only.
import { createHash, createHmac, timingSafeEqual } from "node:crypto";

export const COOKIE = "scriba_session";
export const MAX_AGE_S = 12 * 60 * 60;

function key(): Buffer | null {
  const password = process.env.ADMIN_PASSWORD ?? "";
  const token = process.env.API_TOKEN ?? "";
  if (!password || !token) return null;
  // Changing the password or the token signs everyone out.
  return createHash("sha256").update(`scriba-session\n${token}\n${password}`).digest();
}

function mac(k: Buffer, payload: string): string {
  return createHmac("sha256", k).update(payload).digest("base64url");
}

export function passwordMatches(given: string): boolean {
  const expected = process.env.ADMIN_PASSWORD ?? "";
  if (!expected) return false;
  const a = createHash("sha256").update(given).digest();
  const b = createHash("sha256").update(expected).digest();
  return timingSafeEqual(a, b);
}

export function newSession(nowS = Math.floor(Date.now() / 1000)): string | null {
  const k = key();
  if (!k) return null;
  const payload = String(nowS + MAX_AGE_S);
  return `${payload}.${mac(k, payload)}`;
}

export function validSession(value: string | undefined, nowS = Math.floor(Date.now() / 1000)): boolean {
  const k = key();
  if (!k || !value) return false;
  const [payload, sig] = value.split(".");
  if (!payload || !sig || !/^\d+$/.test(payload)) return false;
  const want = Buffer.from(mac(k, payload));
  const got = Buffer.from(sig);
  return want.length === got.length && timingSafeEqual(want, got) && Number(payload) > nowS;
}

export function configured(): boolean {
  return key() !== null;
}
