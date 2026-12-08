import Link from "next/link";
import { ErrorNote, StatusBadge } from "@/components/bits";
import { api } from "@/lib/api";
import { dateTime, money, STATUS_LABEL } from "@/lib/format";
import type { DocumentSummary, Status } from "@/lib/types";

export const metadata = { title: "Documents · Scriba" };

type SP = { q?: string; status?: string; cursor?: string };

export default async function Documents({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const qs = new URLSearchParams({ limit: "50" });
  if (sp.q) qs.set("q", sp.q);
  if (sp.status) qs.set("status", sp.status);
  if (sp.cursor) qs.set("cursor", sp.cursor);
  let page: { items: DocumentSummary[]; next_cursor: string | null };
  try {
    page = await api(`/v1/documents?${qs}`);
  } catch (e) {
    return <ErrorNote error={e} />;
  }
  const next = new URLSearchParams(qs);
  next.delete("limit");
  if (page.next_cursor) next.set("cursor", page.next_cursor);
  return (
    <>
      <div className="page-head">
        <h1>Documents</h1>
        <form className="inline" method="get" role="search">
          <label className="field compact">
            <span>Search</span>
            <input name="q" defaultValue={sp.q} placeholder="File, vendor or invoice number" />
          </label>
          <label className="field compact">
            <span>Status</span>
            <select name="status" defaultValue={sp.status ?? ""}>
              <option value="">Any</option>
              {(Object.keys(STATUS_LABEL) as Status[]).map((s) => (
                <option key={s} value={s}>
                  {STATUS_LABEL[s]}
                </option>
              ))}
            </select>
          </label>
          <button className="btn">Filter</button>
        </form>
      </div>
      {page.items.length === 0 ? (
        <p className="empty">
          No documents{sp.q || sp.status ? " match this filter" : " yet"}. <Link href="/upload">Upload one</Link>.
        </p>
      ) : (
        <table className="list">
          <thead>
            <tr>
              <th>File</th>
              <th>Vendor</th>
              <th>Invoice</th>
              <th className="num">Total</th>
              <th>Status</th>
              <th>Uploaded</th>
            </tr>
          </thead>
          <tbody>
            {page.items.map((d) => (
              <tr key={d.id}>
                <td>
                  <Link href={`/documents/${d.id}`}>{d.filename}</Link>
                </td>
                <td>{d.vendor_name ?? "—"}</td>
                <td>{d.invoice_number ?? "—"}</td>
                <td className="num">{money(d.total, d.currency)}</td>
                <td>
                  <StatusBadge status={d.status} />
                </td>
                <td className="nowrap">{dateTime(d.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="pager">
        {sp.cursor && <Link href="/documents">First page</Link>}
        {page.next_cursor && <Link href={`/documents?${next}`}>Next page</Link>}
      </div>
    </>
  );
}
