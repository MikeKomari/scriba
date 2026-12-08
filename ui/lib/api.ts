// Server-side calls to the Scriba API. The token never reaches the browser.
import "server-only";

export const API_URL = (process.env.SCRIBA_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    public status: number,
    public title: string,
    public detail?: string,
  ) {
    super(`${status} ${title}`);
  }
}

export function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${process.env.API_TOKEN ?? ""}` };
}

export async function api<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { headers: authHeaders(), cache: "no-store" });
  } catch {
    throw new ApiError(503, "The Scriba API is not reachable");
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => ({}))) as { title?: string; detail?: string };
    throw new ApiError(res.status, body.title ?? res.statusText, body.detail);
  }
  return (await res.json()) as T;
}
