// Browser -> UI server -> API. Adds the API token after checking the session cookie.
import { cookies, headers } from "next/headers";
import { NextResponse } from "next/server";
import { API_URL, authHeaders } from "@/lib/api";
import { COOKIE, validSession } from "@/lib/session";

const PASS_HEADERS = ["content-type", "content-disposition", "cache-control"];

async function forward(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const jar = await cookies();
  if (!validSession(jar.get(COOKIE)?.value)) {
    return NextResponse.json({ title: "Signed out", status: 401 }, { status: 401 });
  }
  if (req.method !== "GET") {
    // CSRF: state changes must come from this site's own pages.
    const h = await headers();
    const origin = h.get("origin");
    const host = h.get("x-forwarded-host") ?? h.get("host");
    if (!origin || !host || new URL(origin).host !== host) {
      return NextResponse.json({ title: "Cross-site request refused", status: 403 }, { status: 403 });
    }
  }
  if (path[0] !== "v1" || path.some((p) => p === ".." || p === "")) {
    return NextResponse.json({ title: "Not found", status: 404 }, { status: 404 });
  }
  const url = `${API_URL}/${path.map(encodeURIComponent).join("/")}${new URL(req.url).search}`;
  const init: RequestInit = { method: req.method, headers: { ...authHeaders() }, cache: "no-store" };
  if (req.method !== "GET") {
    const type = req.headers.get("content-type");
    if (type) (init.headers as Record<string, string>)["content-type"] = type;
    init.body = await req.arrayBuffer();
  }
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    return NextResponse.json({ title: "The Scriba API is not reachable", status: 503 }, { status: 503 });
  }
  const out = new Headers();
  for (const k of PASS_HEADERS) {
    const v = res.headers.get(k);
    if (v) out.set(k, v);
  }
  return new NextResponse(res.body, { status: res.status, headers: out });
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
