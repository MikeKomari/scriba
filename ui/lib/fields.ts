// Read and write dotted field paths on an invoice, immutably.
import type { Invoice } from "./types.ts";

export function getField(inv: Invoice, path: string): string | null {
  let cur: unknown = inv;
  for (const part of path.split(".")) {
    if (cur === null || typeof cur !== "object") return null;
    cur = (cur as Record<string, unknown>)[part];
  }
  return cur === undefined || cur === null ? null : String(cur);
}

export function setField(inv: Invoice, path: string, raw: string): Invoice {
  const value = raw.trim() === "" ? null : raw.trim();
  const parts = path.split(".");
  const next = structuredClone(inv) as unknown as Record<string, unknown>;
  let cur = next;
  for (const part of parts.slice(0, -1)) cur = cur[part] as Record<string, unknown>;
  cur[parts[parts.length - 1]] = value;
  const out = next as unknown as Invoice;
  // A value typed by the reviewer replaces any "why is this empty" note.
  if (value !== null && out.null_reasons[path]) {
    const { [path]: _gone, ...rest } = out.null_reasons;
    out.null_reasons = rest;
  }
  return out;
}
