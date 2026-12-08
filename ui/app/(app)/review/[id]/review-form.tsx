"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronLeft, ChevronRight, Plus, Trash2, X } from "lucide-react";
import { LevelDot, Reasons } from "@/components/bits";
import { getField, setField } from "@/lib/fields";
import { AMOUNT_FIELDS, FIELD_LABEL, FIELDS } from "@/lib/format";
import { matchWords } from "@/lib/highlight";
import type { DocumentDetail, Invoice, LineItem } from "@/lib/types";

type Problem = { title?: string; detail?: string; errors?: { field?: string; message: string }[] };

export function ReviewForm({ doc }: { doc: DocumentDetail }) {
  const router = useRouter();
  const ex = doc.extraction;
  const original = useMemo<Invoice>(
    () =>
      ex?.invoice ??
      ({
        schema_version: 1,
        vendor: { name: null, npwp: null, address: null },
        buyer_name: null,
        invoice_number: null,
        invoice_date: null,
        due_date: null,
        currency: "IDR",
        line_items: [],
        subtotal: null,
        discount: null,
        tax: { rate: null, base: null, amount: null },
        other_charges: null,
        total: null,
        payment: { bank_name: null, account_number: null },
        null_reasons: {},
      } as Invoice),
    [ex],
  );
  const [inv, setInv] = useState<Invoice>(original);
  const [active, setActive] = useState<string>(FIELDS[0]);
  const [page, setPage] = useState(1);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const started = useRef(Date.now());
  const inputs = useRef<Record<string, HTMLInputElement | null>>({});

  const level = (f: string) => ex?.confidence[f]?.level;
  const attention = FIELDS.filter((f) => level(f) !== "high");
  const failing = ex?.checks.filter((c) => c.status !== "pass") ?? [];
  const changed = JSON.stringify(inv) !== JSON.stringify(original);

  const value = getField(inv, active);
  const marks = matchWords(
    doc.words.filter((w) => w.page === page),
    value,
    AMOUNT_FIELDS.has(active),
  );

  const focusField = useCallback((f: string) => {
    setActive(f);
    inputs.current[f]?.focus();
    inputs.current[f]?.select();
  }, []);

  const submit = useCallback(
    async (action: "approve" | "reject") => {
      setBusy(true);
      setProblem(null);
      const body: Record<string, unknown> = {
        action,
        expected_version: doc.version,
        seconds_spent: Math.round((Date.now() - started.current) / 1000),
      };
      if (action === "approve" && changed) body.invoice = inv;
      if (reason.trim()) body.override_reason = reason.trim();
      const res = await fetch(`/api/v1/documents/${doc.id}/review`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        setBusy(false);
        const p = (await res.json().catch(() => ({}))) as Problem;
        setProblem(res.status === 409 ? { ...p, title: "Someone changed this document. Reload the page." } : p);
        return;
      }
      const queue = (await fetch("/api/v1/review-queue?limit=1").then((r) => r.json())) as { items: { id: string }[] };
      const next = queue.items.find((d) => d.id !== doc.id);
      router.push(next ? `/review/${next.id}` : "/review");
      router.refresh();
    },
    [changed, doc.id, doc.version, inv, reason, router],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (!(e.ctrlKey || e.metaKey)) return;
      if (e.key === "Enter") {
        e.preventDefault();
        if (!busy) void submit("approve");
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const list = attention.length ? attention : FIELDS;
        const i = list.indexOf(active);
        const step = e.key === "ArrowDown" ? 1 : -1;
        focusField(list[(i + step + list.length) % list.length] ?? list[0]);
      } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        setPage((p) => Math.min(Math.max(p + (e.key === "ArrowRight" ? 1 : -1), 1), doc.page_count));
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, attention, busy, doc.page_count, focusField, submit]);

  function setItem(i: number, key: keyof LineItem, raw: string) {
    const items = inv.line_items.map((it, j) => (j === i ? { ...it, [key]: raw.trim() === "" ? null : raw.trim() } : it));
    setInv({ ...inv, line_items: items });
  }

  return (
    <div className="review">
      <section className="viewer" aria-label="Page image">
        <div className="viewer-bar">
          <button className="btn icon" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            <ChevronLeft size={16} aria-hidden />
          </button>
          <span className="tabular">
            Page {page} of {doc.page_count}
          </span>
          <button
            className="btn icon"
            aria-label="Next page"
            disabled={page >= doc.page_count}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight size={16} aria-hidden />
          </button>
          <span className="muted small">
            {marks.length ? `${marks.length} match${marks.length > 1 ? "es" : ""} for ${FIELD_LABEL[active]}` : "Click a word to copy it into the selected field"}
          </span>
        </div>
        <div className="page">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={`/api/v1/documents/${doc.id}/pages/${page}`} alt={`Page ${page} of ${doc.filename}`} />
          {doc.words
            .filter((w) => w.page === page)
            .map((w, i) => {
              const hit = marks.includes(w);
              return (
                <button
                  key={i}
                  type="button"
                  tabIndex={-1}
                  className={hit ? "word hit" : "word"}
                  style={{
                    left: `${w.box[0] * 100}%`,
                    top: `${w.box[1] * 100}%`,
                    width: `${(w.box[2] - w.box[0]) * 100}%`,
                    height: `${(w.box[3] - w.box[1]) * 100}%`,
                  }}
                  title={w.text}
                  aria-label={`Use "${w.text}"`}
                  onClick={() => {
                    const cur = getField(inv, active);
                    const text = AMOUNT_FIELDS.has(active) || !cur ? w.text : `${cur} ${w.text}`;
                    setInv(setField(inv, active, text));
                    inputs.current[active]?.focus();
                  }}
                />
              );
            })}
        </div>
      </section>

      <section className="fields" aria-label="Fields">
        <Reasons reasons={doc.review_reasons} />
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void submit("approve");
          }}
        >
          {FIELDS.map((f) => {
            const c = ex?.confidence[f];
            const isAccount = f === "payment.account_number";
            return (
              <label key={f} className={`frow l-${level(f) ?? "none"}${active === f ? " active" : ""}`}>
                <span className="flabel">
                  {FIELD_LABEL[f]} <LevelDot level={level(f)} />
                </span>
                <input
                  ref={(el) => {
                    inputs.current[f] = el;
                  }}
                  value={getField(inv, f) ?? ""}
                  inputMode={AMOUNT_FIELDS.has(f) ? "decimal" : undefined}
                  placeholder={inv.null_reasons[f] ? `empty: ${inv.null_reasons[f]}` : f.endsWith("date") ? "YYYY-MM-DD" : ""}
                  onFocus={() => setActive(f)}
                  onChange={(e) => setInv(setField(inv, f, e.target.value))}
                  autoComplete="off"
                  spellCheck={false}
                  className={AMOUNT_FIELDS.has(f) ? "tabular" : undefined}
                />
                {c && level(f) !== "high" && <span className="hint">{c.explanation}</span>}
                {isAccount && <span className="hint">Masked. Leave as is to keep the stored number.</span>}
              </label>
            );
          })}

          <fieldset className="items">
            <legend>Line items</legend>
            <table>
              <thead>
                <tr>
                  <th>Description</th>
                  <th>Qty</th>
                  <th>Unit price</th>
                  <th>Amount</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {inv.line_items.map((it, i) => (
                  <tr key={i}>
                    {(["description", "quantity", "unit_price", "amount"] as const).map((k) => (
                      <td key={k}>
                        <input
                          aria-label={`Line ${i + 1} ${k.replace("_", " ")}`}
                          value={it[k] ?? ""}
                          onChange={(e) => setItem(i, k, e.target.value)}
                          className={k === "description" ? undefined : "tabular"}
                        />
                      </td>
                    ))}
                    <td>
                      <button
                        type="button"
                        className="btn icon"
                        aria-label={`Remove line ${i + 1}`}
                        onClick={() => setInv({ ...inv, line_items: inv.line_items.filter((_, j) => j !== i) })}
                      >
                        <Trash2 size={16} aria-hidden />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <button
              type="button"
              className="btn ghost"
              onClick={() =>
                setInv({
                  ...inv,
                  line_items: [...inv.line_items, { description: null, quantity: null, unit_price: null, amount: null }],
                })
              }
            >
              <Plus size={16} aria-hidden /> Add line
            </button>
          </fieldset>

          {failing.length > 0 && (
            <div className="checks-box">
              <h3>Checks not passing</h3>
              <ul className="checks">
                {failing.map((c) => (
                  <li key={c.rule} className={`c-${c.status}`}>
                    <strong>{c.status}</strong> {c.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <label className="field">
            <span>Reason (needed to reject, or to approve while a check still fails)</span>
            <textarea value={reason} maxLength={500} rows={2} onChange={(e) => setReason(e.target.value)} />
          </label>

          {problem && (
            <div className="banner danger" role="alert">
              <strong>{problem.title ?? "Not saved"}</strong>
              {problem.detail && <p>{problem.detail}</p>}
              {problem.errors && (
                <ul>
                  {problem.errors.map((er, i) => (
                    <li key={i}>
                      {er.field ? `${FIELD_LABEL[er.field] ?? er.field}: ` : ""}
                      {er.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <div className="actions sticky">
            <button className="btn primary" disabled={busy}>
              <Check size={16} aria-hidden /> {changed ? "Save corrections and approve" : "Approve"}
            </button>
            <button type="button" className="btn danger" disabled={busy} onClick={() => void submit("reject")}>
              <X size={16} aria-hidden /> Reject
            </button>
            <span className="muted small">Ctrl+Enter approve · Ctrl+↑/↓ fields needing attention · Ctrl+←/→ pages</span>
          </div>
        </form>
      </section>
    </div>
  );
}
