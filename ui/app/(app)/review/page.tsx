import Link from "next/link";
import { ErrorNote, StatusBadge } from "@/components/bits";
import { api } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import type { DocumentSummary } from "@/lib/types";

export const metadata = { title: "Review queue · Scriba" };

export default async function Queue() {
  let items: DocumentSummary[];
  try {
    items = (await api<{ items: DocumentSummary[] }>("/v1/review-queue?limit=200")).items;
  } catch (e) {
    return <ErrorNote error={e} />;
  }
  return (
    <>
      <div className="page-head">
        <h1>Review queue</h1>
        {items.length > 0 && (
          <Link className="btn primary" href={`/review/${items[0].id}`}>
            Start with the oldest
          </Link>
        )}
      </div>
      {items.length === 0 ? (
        <p className="empty">Nothing is waiting. New documents that need a person appear here.</p>
      ) : (
        <table className="list">
          <thead>
            <tr>
              <th>File</th>
              <th>Vendor</th>
              <th className="num">Total</th>
              <th>Why</th>
              <th>Status</th>
              <th>Uploaded</th>
            </tr>
          </thead>
          <tbody>
            {items.map((d) => (
              <tr key={d.id}>
                <td>
                  <Link href={`/review/${d.id}`}>{d.filename}</Link>
                </td>
                <td>{d.vendor_name ?? "—"}</td>
                <td className="num">{money(d.total, d.currency)}</td>
                <td className="small">
                  {[...new Set(d.review_reasons.map((r) => r.code.replaceAll("_", " ")))].join(", ")}
                </td>
                <td>
                  <StatusBadge status={d.status} />
                </td>
                <td className="nowrap">{dateTime(d.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
