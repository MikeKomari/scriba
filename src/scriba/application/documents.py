"""Upload (idempotent by hash, ADR 0006), listing, detail, review queue, reprocessing."""

from __future__ import annotations

import base64
import io
import json
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pypdfium2 as pdfium
from PIL import Image

from scriba.adapters.files.store import FileStore, sha256
from scriba.application.errors import (
    Conflict,
    Invalid,
    LimitReached,
    NotFound,
    TooLarge,
    Unsupported,
)
from scriba.settings import Settings

Conn = psycopg.Connection[dict[str, Any]]

PDF, PNG, JPEG = "application/pdf", "image/png", "image/jpeg"
REVIEWABLE = ("in_review", "failed")


def sniff(data: bytes) -> str | None:
    """Media type from the first bytes, never from the file name or the client."""
    if data[:5] == b"%PDF-":
        return PDF
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return PNG
    if data[:3] == b"\xff\xd8\xff":
        return JPEG
    return None


def page_count(data: bytes, media_type: str) -> int:
    if media_type == PDF:
        try:
            doc = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as exc:
            raise Invalid("the PDF cannot be read") from exc
        try:
            return len(doc)
        finally:
            doc.close()
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
    except Exception as exc:  # Pillow raises many types for broken images
        raise Invalid("the image cannot be read") from exc
    return 1


def mask(account: str | None) -> str | None:
    if not account:
        return account
    return "*" * max(len(account) - 4, 0) + account[-4:]


def _clean_name(name: str | None) -> str:
    base = os.path.basename((name or "upload").replace("\\", "/")).strip() or "upload"
    return "".join(c for c in base if c.isprintable())[:200]


def today() -> date:
    return datetime.now(UTC).date()


def usage_today(conn: Conn) -> tuple[int, Decimal]:
    row = conn.execute(
        "SELECT uploads, model_cost_usd FROM usage_daily WHERE day = %s", (today(),)
    ).fetchone()
    return (int(row["uploads"]), Decimal(row["model_cost_usd"])) if row else (0, Decimal(0))


@dataclass(frozen=True)
class Uploaded:
    document: dict[str, Any]
    created: bool


SUMMARY_COLS = (
    "id, filename, media_type, page_count, status, review_reasons, vendor_name, invoice_number, "
    "total, currency, created_at, approved_at, version"
)


def summary(row: dict[str, Any]) -> dict[str, Any]:
    out = {
        k: row[k]
        for k in (
            "id",
            "filename",
            "media_type",
            "page_count",
            "status",
            "review_reasons",
            "vendor_name",
            "invoice_number",
            "currency",
            "created_at",
            "approved_at",
            "version",
        )
    }
    out["id"] = str(row["id"])
    out["total"] = None if row["total"] is None else str(row["total"])
    return out


def upload(
    conn: Conn, store: FileStore, s: Settings, filename: str | None, data: bytes
) -> Uploaded:
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise TooLarge(f"the limit is {s.max_upload_mb} MB")
    if not data:
        raise Invalid("the file is empty")
    media_type = sniff(data)
    if media_type is None:
        raise Unsupported("send a PDF, PNG or JPEG file")
    digest = sha256(data)
    existing = conn.execute(
        f"SELECT {SUMMARY_COLS} FROM documents WHERE file_sha256 = %s", (digest,)
    ).fetchone()
    if existing:
        return Uploaded(summary(existing), created=False)
    pages = page_count(data, media_type)
    if pages > s.max_pages:
        raise Invalid(f"the limit is {s.max_pages} pages; this file has {pages}")
    if s.demo_mode:
        uploads, _ = usage_today(conn)
        if uploads >= s.demo_daily_upload_cap:
            raise LimitReached(f"demo mode allows {s.demo_daily_upload_cap} uploads a day")
    store.put(data)
    doc_id = uuid.uuid4()
    with conn.transaction():
        row = conn.execute(
            f"""INSERT INTO documents (id, file_sha256, filename, media_type, page_count,
                                       size_bytes, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'processing')
                ON CONFLICT (file_sha256) DO NOTHING
                RETURNING {SUMMARY_COLS}""",
            (doc_id, digest, _clean_name(filename), media_type, pages, len(data)),
        ).fetchone()
        if row is None:  # the same file arrived concurrently: return the winner
            row = conn.execute(
                f"SELECT {SUMMARY_COLS} FROM documents WHERE file_sha256 = %s", (digest,)
            ).fetchone()
            assert row is not None  # noqa: S101 (unique row exists after the conflict)
            return Uploaded(summary(row), created=False)
        conn.execute(
            "INSERT INTO jobs (id, document_id, state) VALUES (%s, %s, 'queued')",
            (uuid.uuid4(), doc_id),
        )
        conn.execute(
            """INSERT INTO usage_daily (day, uploads) VALUES (%s, 1)
               ON CONFLICT (day) DO UPDATE SET uploads = usage_daily.uploads + 1""",
            (today(),),
        )
    return Uploaded(summary(row), created=True)


def _cursor_encode(created_at: datetime, doc_id: str) -> str:
    raw = json.dumps([created_at.isoformat(), doc_id]).encode()
    return base64.urlsafe_b64encode(raw).decode()


def _cursor_decode(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        ts, doc_id = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return datetime.fromisoformat(ts), uuid.UUID(doc_id)
    except (ValueError, TypeError) as exc:
        raise Invalid("bad cursor") from exc


def list_documents(
    conn: Conn, status: str | None, q: str | None, limit: int, cursor: str | None
) -> dict[str, Any]:
    where: list[str] = ["TRUE"]
    args: list[Any] = []
    if status:
        where.append("status = %s")
        args.append(status)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(filename ILIKE %s OR vendor_name ILIKE %s OR invoice_number ILIKE %s)")
        args += [like, like, like]
    if cursor:
        ts, cid = _cursor_decode(cursor)
        where.append("(created_at, id) < (%s, %s)")
        args += [ts, cid]
    rows = conn.execute(
        f"SELECT {SUMMARY_COLS} FROM documents WHERE {' AND '.join(where)} "
        "ORDER BY created_at DESC, id DESC LIMIT %s",
        (*args, limit + 1),
    ).fetchall()
    items = [summary(r) for r in rows[:limit]]
    nxt = (
        _cursor_encode(rows[limit - 1]["created_at"], str(rows[limit - 1]["id"]))
        if len(rows) > limit
        else None
    )
    return {"items": items, "next_cursor": nxt}


def review_queue(conn: Conn, limit: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"SELECT {SUMMARY_COLS} FROM documents WHERE status = ANY(%s) "
        "ORDER BY created_at, id LIMIT %s",
        (list(REVIEWABLE), limit),
    ).fetchall()
    return [summary(r) for r in rows]


def _uuid(doc_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(doc_id)
    except ValueError as exc:
        raise NotFound("no such document") from exc


def get_row(conn: Conn, doc_id: str, lock: bool = False) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM documents WHERE id = %s" + (" FOR UPDATE" if lock else ""), (_uuid(doc_id),)
    ).fetchone()
    if row is None:
        raise NotFound("no such document")
    return row


def current_extraction(conn: Conn, doc_id: uuid.UUID) -> dict[str, Any] | None:
    return conn.execute(
        "SELECT * FROM extractions WHERE document_id = %s AND is_current", (doc_id,)
    ).fetchone()


def _masked_invoice(data: dict[str, Any], reveal: bool) -> dict[str, Any]:
    if reveal or not isinstance(data.get("payment"), dict):
        return data
    out = dict(data)
    out["payment"] = dict(data["payment"])
    out["payment"]["account_number"] = mask(data["payment"].get("account_number"))
    return out


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def detail(conn: Conn, doc_id: str, reveal: bool = False) -> dict[str, Any]:
    row = get_row(conn, doc_id)
    did = row["id"]
    if reveal:
        with conn.transaction():
            conn.execute(
                "INSERT INTO audit_log (document_id, action) VALUES (%s, 'reveal_account_number')",
                (did,),
            )
    out = summary(row)
    out["sha256"] = row["file_sha256"]
    out["last_error"] = row["last_error"]
    ex = current_extraction(conn, did)
    out["extraction"] = (
        None
        if ex is None
        else {
            "version": ex["version"],
            "extractor": ex["extractor"],
            "invoice": _masked_invoice(ex["data"], reveal),
            "checks": ex["validation"],
            "confidence": ex["field_confidence"],
            "revision_rounds": ex["revision_rounds"],
            "created_at": ex["created_at"],
        }
    )
    out["words"] = [
        {"page": w["page"], "text": w["text"], "box": [round(float(b), 5) for b in w["box"]]}
        for w in conn.execute(
            "SELECT page, text, box FROM ocr_words WHERE document_id = %s ORDER BY id", (did,)
        )
    ]
    secrets = set() if reveal else _account_numbers(conn, did)
    for w in out["words"]:
        w["text"] = _redact(w["text"], secrets)
    run = conn.execute(
        "SELECT run_id FROM trace_steps WHERE document_id = %s ORDER BY id DESC LIMIT 1", (did,)
    ).fetchone()
    steps = (
        []
        if run is None
        else conn.execute(
            "SELECT seq, kind, name, input, output, error, latency_ms, model, tokens_in, "
            "tokens_out, cost_usd FROM trace_steps WHERE document_id = %s AND run_id = %s "
            "ORDER BY seq",
            (did, run["run_id"]),
        ).fetchall()
    )
    out["trace"] = [
        {
            **s,
            "cost_usd": None if s["cost_usd"] is None else str(s["cost_usd"]),
            "input": s["input"] if reveal else _redact(s["input"], secrets),
            "output": s["output"] if reveal else _redact(s["output"], secrets),
        }
        for s in steps
    ]
    reviews = conn.execute(
        "SELECT r.id, r.action, r.override_reason, r.reviewed_at, r.seconds_spent, "
        "coalesce(array_agg(c.field_path) FILTER (WHERE c.id IS NOT NULL), '{}') AS fields "
        "FROM reviews r LEFT JOIN corrections c ON c.review_id = r.id "
        "WHERE r.document_id = %s GROUP BY r.id ORDER BY r.reviewed_at",
        (did,),
    ).fetchall()
    out["reviews"] = [
        {
            "action": r["action"],
            "override_reason": r["override_reason"],
            "reviewed_at": r["reviewed_at"],
            "seconds_spent": r["seconds_spent"],
            "corrected_fields": list(r["fields"]),
        }
        for r in reviews
    ]
    result: dict[str, Any] = _json_safe(out)
    return result


def _account_numbers(conn: Conn, did: str) -> set[str]:
    """Every account number any extraction of this document holds (to mask in free text)."""
    rows = conn.execute(
        "SELECT DISTINCT data->'payment'->>'account_number' AS a FROM extractions "
        "WHERE document_id = %s",
        (did,),
    ).fetchall()
    return {r["a"] for r in rows if r["a"] and len(r["a"]) > 4}


def _redact(value: Any, secrets: set[str]) -> Any:
    """Mask account numbers in trace payloads: by key, and inside any text (raw model replies,
    OCR text in prompts)."""
    if isinstance(value, dict):
        return {
            k: (mask(v) if k == "account_number" and isinstance(v, str) else _redact(v, secrets))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(v, secrets) for v in value]
    if isinstance(value, str):
        for a in secrets:
            value = value.replace(a, mask(a) or "")
    return value


def reprocess(conn: Conn, doc_id: str) -> dict[str, Any]:
    with conn.transaction():
        row = get_row(conn, doc_id, lock=True)
        if row["status"] not in REVIEWABLE:
            raise Conflict(
                f"only documents in review or failed can be reprocessed (is {row['status']})"
            )
        busy = conn.execute(
            "SELECT 1 FROM jobs WHERE document_id = %s AND state = 'queued'", (row["id"],)
        ).fetchone()
        if not busy:
            conn.execute(
                "INSERT INTO jobs (id, document_id, state) VALUES (%s, %s, 'queued')",
                (uuid.uuid4(), row["id"]),
            )
        new = conn.execute(
            "UPDATE documents SET status = 'processing', review_reasons = '[]', "
            f"last_error = NULL, version = version + 1 WHERE id = %s RETURNING {SUMMARY_COLS}",
            (row["id"],),
        ).fetchone()
    assert new is not None  # noqa: S101 (row locked above)
    return summary(new)
