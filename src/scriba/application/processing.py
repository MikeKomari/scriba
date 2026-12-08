"""Process one queued document (TSD "Processing pipeline"; ADR 0005, 0007, 0009, 0012).

Claiming, in two short steps so a crashing document is still counted:
1. pick a due job with FOR UPDATE SKIP LOCKED, add one attempt and push `run_after`
   into the future (the retry time if this attempt dies), commit;
2. lock the job row again and hold it while processing; write every result (extraction,
   trace, word boxes, status, outbox events) and the job's end state in that same
   transaction. A crash rolls everything back and releases the lock; the attempt stays.
"""

from __future__ import annotations

import io
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from PIL import Image

from scriba.adapters.document.spans import pdf_spans
from scriba.adapters.document.text import PageText, image_text, pdf_text, render
from scriba.adapters.document.words import Word, layer_words, ocr_words
from scriba.adapters.files.store import FileStore
from scriba.adapters.model.client import ModelError, TextModel
from scriba.application.agent import AgentConfig
from scriba.application.documents import PDF, Conn, today
from scriba.application.pipeline import DocumentInput, PipelineConfig, process
from scriba.application.trace import StepKind, Trace
from scriba.baseline.ocr_rules import extract as baseline_extract
from scriba.domain.confidence import ConfidenceRules, FieldConfidence
from scriba.domain.evidence import VendorEntry, VendorMaster
from scriba.domain.injection import scan
from scriba.domain.routing import Decision, Reason, ReasonCode, Route, route
from scriba.domain.schema import Invoice
from scriba.domain.tax import TaxRules
from scriba.domain.validate import Check, validate
from scriba.settings import Settings

log = logging.getLogger("scriba.worker")

ModelFactory = Callable[[], TextModel | None]
RETRY_BASE_S = 30
RETRY_MAX_S = 3600


def backoff(attempt: int) -> timedelta:
    return timedelta(seconds=min(RETRY_BASE_S * 2 ** max(attempt - 1, 0), RETRY_MAX_S))


@dataclass
class Outcome:
    invoice: Invoice | None
    checks: list[Check]
    confidence: dict[str, FieldConfidence]
    route: Route
    trace: Trace
    extractor: str
    words: list[Word] = field(default_factory=list)
    rounds: int = 0


def claim(conn: Conn, s: Settings) -> dict[str, Any] | None:
    """Step 1: count an attempt on a due job. Returns the job, or None if nothing is due."""
    with conn.transaction():
        row = conn.execute(
            """SELECT id, document_id, attempts FROM jobs
               WHERE state = 'queued' AND run_after <= now()
               ORDER BY run_after LIMIT 1 FOR UPDATE SKIP LOCKED"""
        ).fetchone()
        if row is None:
            return None
        attempt = int(row["attempts"]) + 1
        conn.execute(
            "UPDATE jobs SET attempts = %s, run_after = now() + %s, updated_at = now() "
            "WHERE id = %s",
            (attempt, backoff(attempt), row["id"]),
        )
    return {**row, "attempts": attempt}


def _vendors(conn: Conn) -> VendorMaster | None:
    rows = conn.execute("SELECT name, npwp, bank_name, account_number FROM vendors").fetchall()
    if not rows:
        return None
    return VendorMaster(
        [VendorEntry(r["name"], r["npwp"], r["bank_name"], r["account_number"]) for r in rows]
    )


def _read(data: bytes, media_type: str) -> tuple[list[PageText], Callable[[int], Image.Image]]:
    pages = pdf_text(data) if media_type == PDF else image_text(data)
    rendered: list[Image.Image] = []

    def image(n: int) -> Image.Image:
        if not rendered:
            rendered.extend(
                render(data) if media_type == PDF else [Image.open(io.BytesIO(data)).convert("L")]
            )
        return rendered[n]

    return pages, image


def _words(
    data: bytes, media_type: str, pages: list[PageText], image: Callable[[int], Image.Image]
) -> list[Word]:
    """Word boxes for highlighting. Accepting a second OCR pass on scans (about the same
    time again per page) because Tesseract's text and box outputs come from separate calls
    and the text must stay identical to what evaluation measured."""
    if media_type == PDF and pages and pages[0].source == "text_layer":
        return layer_words(data)
    return [w for n in range(len(pages)) for w in ocr_words(image(n), n)]


def _baseline(
    pages: list[PageText], spans_flags: list[Any], tax: TaxRules, forced: tuple[Reason, ...]
) -> Outcome:
    trace = Trace()
    trace.add(
        StepKind.INJECTION_SCAN,
        "scan",
        output=[
            {"kind": f.kind.value, "page": f.page + 1, "reason": f.reason} for f in spans_flags
        ],
    )
    with trace.timed() as t:
        inv = baseline_extract("\n".join(p.text for p in pages))
    trace.add(
        StepKind.MODEL_CALL,
        "baseline (OCR + rules, no model)",
        output=inv.model_dump(mode="json"),
        latency_ms=t["ms"],
        model="baseline",
    )
    checks = validate(inv, tax)
    trace.add(
        StepKind.VALIDATION,
        "final",
        output=[{"rule": c.rule, "status": c.status.value, "message": c.message} for c in checks],
    )
    r = route(
        extraction_ok=True, checks=checks, confidence={}, flags=spans_flags, forced_reasons=forced
    )
    trace.add(StepKind.ROUTING, "route", output={"decision": r.decision.value})
    return Outcome(inv, checks, {}, r, trace, "baseline")


def duplicate_of(conn: Conn, doc_id: uuid.UUID, inv: Invoice) -> uuid.UUID | None:
    """PRD R-20: another live document with the same vendor, invoice number and total."""
    if not inv.invoice_number or inv.total is None:
        return None
    row = conn.execute(
        """SELECT id FROM documents
           WHERE id <> %s AND status <> 'rejected' AND total = %s
             AND lower(invoice_number) = lower(%s)
             AND ((vendor_npwp IS NOT NULL AND vendor_npwp = %s)
                  OR lower(coalesce(vendor_name, '')) = lower(coalesce(%s, '')))
           LIMIT 1""",
        (doc_id, inv.total, inv.invoice_number, inv.vendor.npwp, inv.vendor.name),
    ).fetchone()
    return None if row is None else row["id"]


def extract_document(
    conn: Conn,
    doc: dict[str, Any],
    data: bytes,
    s: Settings,
    model_factory: ModelFactory,
    tax: TaxRules,
    rules: ConfidenceRules,
) -> Outcome:
    """Everything except persistence. Raises ModelError when the model cannot be reached."""
    pages, image = _read(data, doc["media_type"])
    spans = pdf_spans(data) if pages and pages[0].source == "text_layer" else []
    words = _words(data, doc["media_type"], pages, image)
    forced: list[Reason] = []
    model = model_factory()
    if model is not None and s.demo_mode:
        _, spent = _usage(conn)
        if spent >= s.demo_daily_cost_cap_usd:
            model = None
            forced.append(
                Reason(ReasonCode.MODEL_UNAVAILABLE, "model", "demo daily model spend cap reached")
            )
    if model is None:
        if not forced:
            forced.append(
                Reason(
                    ReasonCode.MODEL_UNAVAILABLE,
                    "model",
                    "no model key configured: extracted by OCR + rules",
                )
            )
        flags = scan([(p.page, p.text) for p in pages], spans)
        out = _baseline(pages, flags, tax, tuple(forced))
    else:
        cfg = PipelineConfig(agent=AgentConfig(max_rounds=s.max_revision_rounds))
        res = process(DocumentInput(pages, spans, image), model, tax, rules, _vendors(conn), cfg)
        out = Outcome(
            res.invoice,
            res.checks,
            res.confidence,
            res.route,
            res.trace,
            "agent",
            rounds=len(res.revision.rounds) if res.revision else 0,
        )
    out.words = words
    if out.invoice is not None:
        dup = duplicate_of(conn, doc["id"], out.invoice)
        if dup is not None:
            reason = Reason(
                ReasonCode.POSSIBLE_DUPLICATE,
                str(dup),
                "same vendor, invoice number and total as another document",
            )
            out.route = Route(Decision.REVIEW, (*out.route.reasons, reason))
    return out


def _usage(conn: Conn) -> tuple[int, Decimal]:
    from scriba.application.documents import usage_today

    return usage_today(conn)


def _reasons(r: Route) -> str:
    return json.dumps(
        [{"code": x.code.value, "subject": x.subject, "message": x.message} for x in r.reasons]
    )


def _conf_json(conf: dict[str, FieldConfidence]) -> str:
    return json.dumps(
        {
            f: {
                "level": c.level.value,
                "signals": sorted(x.value for x in c.signals),
                "explanation": c.explanation,
            }
            for f, c in conf.items()
        }
    )


def _checks_json(checks: list[Check]) -> str:
    return json.dumps(
        [
            {
                "rule": c.rule,
                "status": c.status.value,
                "fields": list(c.fields),
                "message": c.message,
            }
            for c in checks
        ]
    )


def save_extraction(
    conn: Conn,
    doc_id: uuid.UUID,
    extractor: str,
    inv: Invoice,
    checks: list[Check],
    conf: dict[str, FieldConfidence] | None = None,
    rounds: int = 0,
) -> int:
    v = conn.execute(
        "SELECT coalesce(max(version), 0) + 1 AS v FROM extractions WHERE document_id = %s",
        (doc_id,),
    ).fetchone()
    version = int(v["v"]) if v else 1
    conn.execute(
        "UPDATE extractions SET is_current = false WHERE document_id = %s AND is_current", (doc_id,)
    )
    conn.execute(
        """INSERT INTO extractions (id, document_id, version, extractor, schema_version, data,
                                    field_confidence, validation, revision_rounds, is_current)
           VALUES (%s, %s, %s, %s, 1, %s, %s, %s, %s, true)""",
        (
            uuid.uuid4(),
            doc_id,
            version,
            extractor,
            inv.model_dump_json(),
            _conf_json(conf or {}),
            _checks_json(checks),
            rounds,
        ),
    )
    conn.execute(
        """UPDATE documents SET vendor_name = %s, vendor_npwp = %s, invoice_number = %s,
                                total = %s, currency = %s WHERE id = %s""",
        (inv.vendor.name, inv.vendor.npwp, inv.invoice_number, inv.total, inv.currency, doc_id),
    )
    return version


def _save_trace(conn: Conn, doc_id: uuid.UUID, trace: Trace) -> Decimal:
    run_id = uuid.uuid4()
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO trace_steps (document_id, run_id, seq, kind, name, input, output, error,
                   latency_ms, model, tokens_in, tokens_out, cost_usd)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    doc_id,
                    run_id,
                    st.seq,
                    st.kind.value,
                    st.name,
                    json.dumps(st.input, default=str),
                    json.dumps(st.output, default=str),
                    st.error,
                    st.latency_ms,
                    st.model,
                    st.tokens_in,
                    st.tokens_out,
                    st.cost_usd,
                )
                for st in trace.steps
            ],
        )
    return sum((st.cost_usd or Decimal(0) for st in trace.steps), Decimal(0))


def _save_words(conn: Conn, doc_id: uuid.UUID, words: list[Word]) -> None:
    conn.execute("DELETE FROM ocr_words WHERE document_id = %s", (doc_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO ocr_words (document_id, page, text, box) VALUES (%s, %s, %s, %s)",
            [(doc_id, w.page + 1, w.text, [w.box.x0, w.box.y0, w.box.x1, w.box.y1]) for w in words],
        )


def outbox_for_approval(conn: Conn, s: Settings, doc_id: uuid.UUID, event: str) -> None:
    """ADR 0009: written in the approving transaction; the worker delivers it."""
    row = conn.execute(
        "SELECT d.file_sha256, d.approved_at, e.data FROM documents d "
        "JOIN extractions e ON e.document_id = d.id AND e.is_current WHERE d.id = %s",
        (doc_id,),
    ).fetchone()
    if row is None:
        return
    if s.webhook_configured:
        eid = uuid.uuid4()
        payload = {
            "event_id": str(eid),
            "type": event,
            "document_id": str(doc_id),
            "approved_at": row["approved_at"].isoformat(),
            "invoice": row["data"],
        }
        conn.execute(
            "INSERT INTO outbox_events (id, document_id, target, type, payload, state) "
            "VALUES (%s, %s, 'webhook', %s, %s, 'pending')",
            (eid, doc_id, event, json.dumps(payload)),
        )
    audit_event(conn, s, doc_id, event, {"sha256": row["file_sha256"]})


def audit_event(
    conn: Conn, s: Settings, doc_id: uuid.UUID, event: str, extra: dict[str, Any] | None = None
) -> None:
    """Catena audit event: ids and outcomes only, never document content (best effort)."""
    if not s.catena_enabled:
        return
    eid = uuid.uuid4()
    payload = {
        "event_id": str(eid),
        "type": event,
        "document_id": str(doc_id),
        "at": datetime.now(UTC).isoformat(),
        **(extra or {}),
    }
    conn.execute(
        "INSERT INTO outbox_events (id, document_id, target, type, payload, state) "
        "VALUES (%s, %s, 'catena', %s, %s, 'pending')",
        (eid, doc_id, event, json.dumps(payload)),
    )


def run_once(
    conn: Conn,
    store: FileStore,
    s: Settings,
    model_factory: ModelFactory,
    tax: TaxRules,
    rules: ConfidenceRules,
) -> bool:
    """Process at most one job. Returns False when nothing was due."""
    job = claim(conn, s)
    if job is None:
        return False
    start = time.perf_counter()
    with conn.transaction():
        locked = conn.execute(
            "SELECT id FROM jobs WHERE id = %s AND state = 'queued' FOR UPDATE SKIP LOCKED",
            (job["id"],),
        ).fetchone()
        if locked is None:  # another worker holds it: let it finish
            return True
        doc = conn.execute(
            "SELECT * FROM documents WHERE id = %s FOR UPDATE", (job["document_id"],)
        ).fetchone()
        assert doc is not None  # noqa: S101 (foreign key)
        try:
            out = extract_document(
                conn, doc, store.get(doc["file_sha256"]), s, model_factory, tax, rules
            )
        except ModelError as exc:
            _retry_or_fail(conn, s, job, doc, f"model API: {exc}")
            return True
        except Exception as exc:  # poison document or bug: count it, never loop forever
            log.exception(
                "job failed", extra={"job_id": str(job["id"]), "error": type(exc).__name__}
            )
            _retry_or_fail(conn, s, job, doc, f"processing error ({type(exc).__name__})")
            return True
        _persist(conn, s, doc["id"], out)
        conn.execute(
            "UPDATE jobs SET state = 'done', last_error = NULL, updated_at = now() WHERE id = %s",
            (job["id"],),
        )
    log.info(
        "job done",
        extra={
            "job_id": str(job["id"]),
            "document_id": str(doc["id"]),
            "decision": out.route.decision.value,
            "seconds": round(time.perf_counter() - start, 2),
        },
    )
    return True


def _persist(conn: Conn, s: Settings, doc_id: uuid.UUID, out: Outcome) -> None:
    cost = _save_trace(conn, doc_id, out.trace)
    _save_words(conn, doc_id, out.words)
    if cost:
        conn.execute(
            """INSERT INTO usage_daily (day, model_cost_usd) VALUES (%s, %s)
               ON CONFLICT (day) DO UPDATE SET model_cost_usd = usage_daily.model_cost_usd + %s""",
            (today(), cost, cost),
        )
    if out.invoice is None:
        conn.execute(
            "UPDATE documents SET status = 'failed', review_reasons = %s, processed_at = now(), "
            "last_error = 'no valid extraction', version = version + 1 WHERE id = %s",
            (_reasons(out.route), doc_id),
        )
        audit_event(conn, s, doc_id, "document.failed")
        return
    save_extraction(
        conn, doc_id, out.extractor, out.invoice, out.checks, out.confidence, out.rounds
    )
    if out.route.decision is Decision.AUTO_APPROVE:
        conn.execute(
            "UPDATE documents SET status = 'auto_approved', review_reasons = '[]', "
            "processed_at = now(), approved_at = now(), last_error = NULL, version = version + 1 "
            "WHERE id = %s",
            (doc_id,),
        )
        outbox_for_approval(conn, s, doc_id, "invoice.approved")
    else:
        conn.execute(
            "UPDATE documents SET status = 'in_review', review_reasons = %s, processed_at = now(), "
            "last_error = NULL, version = version + 1 WHERE id = %s",
            (_reasons(out.route), doc_id),
        )
        audit_event(conn, s, doc_id, "document.in_review")


def _retry_or_fail(
    conn: Conn, s: Settings, job: dict[str, Any], doc: dict[str, Any], error: str
) -> None:
    error = error[:300]
    if job["attempts"] >= s.worker_max_attempts:
        conn.execute(
            "UPDATE jobs SET state = 'failed', last_error = %s, updated_at = now() WHERE id = %s",
            (error, job["id"]),
        )
        reason = [
            {
                "code": "processing_failed",
                "subject": "job",
                "message": f"gave up after {job['attempts']} attempts: {error}",
            }
        ]
        conn.execute(
            "UPDATE documents SET status = 'failed', review_reasons = %s, last_error = %s, "
            "processed_at = now(), version = version + 1 WHERE id = %s",
            (json.dumps(reason), error, doc["id"]),
        )
        audit_event(conn, s, doc["id"], "document.failed")
    else:
        conn.execute(
            "UPDATE jobs SET last_error = %s, updated_at = now() WHERE id = %s", (error, job["id"])
        )
        conn.execute("UPDATE documents SET last_error = %s WHERE id = %s", (error, doc["id"]))
