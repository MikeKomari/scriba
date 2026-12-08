"""ERP-ready export (PRD R-14; TSD "Export format") and the corrections suite (R-12)."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from typing import Any

from scriba.application.documents import Conn

APPROVED = ("auto_approved", "approved", "exported")

CSV_COLUMNS = (
    "document_id",
    "approved_at",
    "vendor_name",
    "vendor_npwp",
    "buyer_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "discount",
    "tax_rate",
    "tax_base",
    "tax_amount",
    "other_charges",
    "total",
    "bank_name",
    "account_number",
    "line_no",
    "line_description",
    "line_quantity",
    "line_unit_price",
    "line_amount",
)
# Free-text columns: a cell starting with = + - @ would run as a formula in a spreadsheet.
TEXT_COLUMNS = frozenset(
    {"vendor_name", "buyer_name", "invoice_number", "bank_name", "line_description"}
)


def _safe(col: str, value: Any) -> str:
    text = "" if value is None else str(value)
    if col in TEXT_COLUMNS and text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def approved_between(
    conn: Conn, since: datetime, until: datetime | None, mark_exported: bool = True
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT d.id, d.status, d.approved_at, e.data FROM documents d "
        "JOIN extractions e ON e.document_id = d.id AND e.is_current "
        "WHERE d.status = ANY(%s) AND d.approved_at >= %s "
        "AND (%s::timestamptz IS NULL OR d.approved_at < %s) ORDER BY d.approved_at, d.id",
        (list(APPROVED), since, until, until),
    ).fetchall()
    if mark_exported and rows:
        with conn.transaction():
            conn.execute(
                "UPDATE documents SET status = 'exported', exported_at = now(), "
                "version = version + 1 WHERE id = ANY(%s) AND status <> 'exported'",
                ([r["id"] for r in rows],),
            )
    return [
        {
            "document_id": str(r["id"]),
            "status": "exported" if mark_exported else r["status"],
            "approved_at": r["approved_at"].isoformat(),
            "invoice": r["data"],
        }
        for r in rows
    ]


def to_csv(items: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for it in items:
        inv = it["invoice"]
        vendor, tax, pay = inv.get("vendor") or {}, inv.get("tax") or {}, inv.get("payment") or {}
        head = {
            "document_id": it["document_id"],
            "approved_at": it["approved_at"],
            "vendor_name": vendor.get("name"),
            "vendor_npwp": vendor.get("npwp"),
            "buyer_name": inv.get("buyer_name"),
            "invoice_number": inv.get("invoice_number"),
            "invoice_date": inv.get("invoice_date"),
            "due_date": inv.get("due_date"),
            "currency": inv.get("currency"),
            "subtotal": inv.get("subtotal"),
            "discount": inv.get("discount"),
            "tax_rate": tax.get("rate"),
            "tax_base": tax.get("base"),
            "tax_amount": tax.get("amount"),
            "other_charges": inv.get("other_charges"),
            "total": inv.get("total"),
            "bank_name": pay.get("bank_name"),
            "account_number": pay.get("account_number"),
        }
        lines = inv.get("line_items") or [None]
        for n, line in enumerate(lines, 1):
            row = dict(head)
            if line is not None:
                row.update(
                    {
                        "line_no": n,
                        "line_description": line.get("description"),
                        "line_quantity": line.get("quantity"),
                        "line_unit_price": line.get("unit_price"),
                        "line_amount": line.get("amount"),
                    }
                )
            w.writerow([_safe(c, row.get(c)) for c in CSV_COLUMNS])
    return buf.getvalue()


def corrections_suite(conn: Conn) -> dict[str, Any]:
    """Reviewer corrections as provisional Mensura cases (format: scriba.evaluation.mensura)."""
    rows = conn.execute(
        "SELECT c.document_id, d.file_sha256, d.media_type, d.filename, c.field_path, "
        "c.corrected_value, c.confidence_was FROM corrections c "
        "JOIN documents d ON d.id = c.document_id ORDER BY c.document_id, c.field_path"
    ).fetchall()
    cases: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = str(r["document_id"])
        case = cases.setdefault(
            key,
            {
                "id": f"review-{key}",
                "input": {
                    "sha256": r["file_sha256"],
                    "media_type": r["media_type"],
                    "filename": r["filename"],
                },
                "expected": {},
                "fields": [],
                "tags": {"source": "review"},
                "severity": "normal",
                "confidence_was": {},
            },
        )
        case["expected"][r["field_path"]] = r["corrected_value"]
        case["fields"].append(r["field_path"])
        case["confidence_was"][r["field_path"]] = r["confidence_was"]
    suite: dict[str, Any] = json.loads(
        json.dumps(
            {
                "suite": "scriba-review-corrections",
                "version": 1,
                "format": "scriba-provisional-mensura-1",
                "case_count": len(cases),
                "cases": list(cases.values()),
            },
            default=str,
        )
    )
    return suite
