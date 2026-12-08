import Link from "next/link";
import { Eye, EyeOff } from "lucide-react";
import { ErrorNote, LevelDot, Reasons, StatusBadge } from "@/components/bits";
import { ReprocessButton } from "@/components/reprocess";
import { Trace } from "@/components/trace";
import { api } from "@/lib/api";
import { getField } from "@/lib/fields";
import { AMOUNT_FIELDS, dateTime, FIELD_LABEL, FIELDS, money } from "@/lib/format";
import type { DocumentDetail } from "@/lib/types";

export const metadata = { title: "Document · Scriba" };

export default async function DocumentPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ reveal?: string }>;
}) {
  const { id } = await params;
  const reveal = (await searchParams).reveal === "1";
  let d: DocumentDetail;
  try {
    d = await api<DocumentDetail>(`/v1/documents/${encodeURIComponent(id)}${reveal ? "?reveal=true" : ""}`);
  } catch (e) {
    return <ErrorNote error={e} />;
  }
  const ex = d.extraction;
  const reviewable = d.status === "in_review" || d.status === "failed";
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{d.filename}</h1>
          <p className="muted">
            {d.page_count} page{d.page_count === 1 ? "" : "s"} · uploaded {dateTime(d.created_at)} · version {d.version}
          </p>
        </div>
        <div className="actions">
          <StatusBadge status={d.status} />
          {reviewable && (
            <Link className="btn primary" href={`/review/${d.id}`}>
              Review
            </Link>
          )}
          {reviewable && <ReprocessButton id={d.id} />}
        </div>
      </div>
      <Reasons reasons={d.review_reasons} />

      {ex ? (
        <section>
          <div className="section-head">
            <h2>
              Fields <small className="muted">read by {ex.extractor}, {ex.revision_rounds} re-check rounds</small>
            </h2>
            <Link className="btn ghost" href={reveal ? `/documents/${d.id}` : `/documents/${d.id}?reveal=1`}>
              {reveal ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
              {reveal ? "Hide account number" : "Show account number (logged)"}
            </Link>
          </div>
          <table>
            <tbody>
              {FIELDS.map((f) => {
                const v = getField(ex.invoice, f);
                const c = ex.confidence[f];
                return (
                  <tr key={f}>
                    <th scope="row">{FIELD_LABEL[f]}</th>
                    <td className={AMOUNT_FIELDS.has(f) ? "num" : undefined}>
                      {AMOUNT_FIELDS.has(f) ? money(v) : (v ?? <span className="muted">{ex.invoice.null_reasons[f] ?? "—"}</span>)}
                    </td>
                    <td>{c && <LevelDot level={c.level} />}</td>
                    <td className="muted small">{c?.explanation}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <h3>Line items</h3>
          {ex.invoice.line_items.length === 0 ? (
            <p className="muted">None read.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Description</th>
                  <th className="num">Qty</th>
                  <th className="num">Unit price</th>
                  <th className="num">Amount</th>
                </tr>
              </thead>
              <tbody>
                {ex.invoice.line_items.map((it, i) => (
                  <tr key={i}>
                    <td>{it.description ?? "—"}</td>
                    <td className="num">{it.quantity ?? "—"}</td>
                    <td className="num">{money(it.unit_price)}</td>
                    <td className="num">{money(it.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <h3>Checks</h3>
          <ul className="checks">
            {ex.checks.map((c) => (
              <li key={c.rule} className={`c-${c.status}`}>
                <strong>{c.status}</strong> {c.rule}: {c.message}
              </li>
            ))}
          </ul>
        </section>
      ) : (
        <p className="empty">{d.status === "processing" ? "Still processing. Refresh in a moment." : "No extraction."}</p>
      )}

      <section>
        <h2>Trace</h2>
        <Trace steps={d.trace} />
      </section>

      {d.reviews.length > 0 && (
        <section>
          <h2>Reviews</h2>
          <ul>
            {d.reviews.map((r, i) => (
              <li key={i}>
                {dateTime(r.reviewed_at)}: {r.action.replaceAll("_", " ")}
                {r.corrected_fields.length ? ` (${r.corrected_fields.map((f) => FIELD_LABEL[f] ?? f).join(", ")})` : ""}
                {r.override_reason ? `. Reason: ${r.override_reason}` : ""}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
