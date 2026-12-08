"""Dashboard numbers, vendor master list and the configuration summary."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from scriba.application.documents import Conn, mask, usage_today
from scriba.application.errors import Invalid
from scriba.domain.normalize import normalize_npwp
from scriba.settings import Settings

VENDOR_COLUMNS = ("name", "npwp", "bank_name", "account_number")
MAX_VENDORS = 50_000


def stats(conn: Conn, start: date, end: date) -> dict[str, Any]:
    if end < start:
        raise Invalid("'to' is before 'from'")
    lo = datetime.combine(start, time.min).astimezone()
    hi = datetime.combine(end + timedelta(days=1), time.min).astimezone()
    by_status = {
        r["status"]: int(r["n"])
        for r in conn.execute(
            "SELECT status, count(*) AS n FROM documents WHERE created_at >= %s AND "
            "created_at < %s GROUP BY status",
            (lo, hi),
        )
    }
    uploaded = sum(by_status.values())
    processed = uploaded - by_status.get("processing", 0)
    auto = conn.execute(
        "SELECT count(*) AS n FROM documents d WHERE created_at >= %s AND created_at < %s AND "
        "approved_at IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM reviews r WHERE r.document_id = d.id)",
        (lo, hi),
    ).fetchone()
    queue = conn.execute(
        "SELECT count(*) AS n, extract(epoch FROM now() - min(created_at)) / 3600 AS hours "
        "FROM documents WHERE status IN ('in_review', 'failed')"
    ).fetchone()
    review = conn.execute(
        "SELECT avg(seconds_spent) AS s FROM reviews WHERE reviewed_at >= %s AND "
        "reviewed_at < %s AND seconds_spent > 0",
        (lo, hi),
    ).fetchone()
    cost = conn.execute(
        "SELECT coalesce(sum(model_cost_usd), 0) AS c FROM usage_daily WHERE day BETWEEN %s AND %s",
        (start, end),
    ).fetchone()
    corrections = {
        r["field_path"]: int(r["n"])
        for r in conn.execute(
            "SELECT c.field_path, count(*) AS n FROM corrections c JOIN reviews r "
            "ON r.id = c.review_id WHERE r.reviewed_at >= %s AND r.reviewed_at < %s "
            "GROUP BY c.field_path ORDER BY n DESC",
            (lo, hi),
        )
    }
    jobs = conn.execute("SELECT count(*) AS n FROM jobs WHERE state = 'failed'").fetchone()
    outbox = {
        r["state"]: int(r["n"])
        for r in conn.execute("SELECT state, count(*) AS n FROM outbox_events GROUP BY state")
    }
    assert auto and queue and review and cost and jobs  # noqa: S101 (aggregates return a row)
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "uploaded": uploaded,
        "by_status": by_status,
        "straight_through_rate": (int(auto["n"]) / processed) if processed else None,
        "review_queue_size": int(queue["n"]),
        "oldest_in_queue_hours": None
        if queue["hours"] is None
        else round(float(queue["hours"]), 2),
        "mean_review_seconds": None if review["s"] is None else round(float(review["s"]), 1),
        "model_cost_usd": str(Decimal(cost["c"])),
        "corrections_by_field": corrections,
        "failed_jobs": int(jobs["n"]),
        "pending_deliveries": outbox.get("pending", 0),
        "dead_deliveries": outbox.get("dead", 0),
    }


def replace_vendors(conn: Conn, text: str) -> int:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in VENDOR_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise Invalid(f"missing column(s): {', '.join(missing)}")
    rows: list[tuple[Any, ...]] = []
    errors: list[dict[str, str]] = []
    for n, r in enumerate(reader, 2):
        name = (r.get("name") or "").strip()
        if not name:
            continue
        raw_npwp = (r.get("npwp") or "").strip()
        npwp = normalize_npwp(raw_npwp) if raw_npwp else None
        if raw_npwp and npwp is None:
            errors.append({"field": f"line {n}", "message": "NPWP must have 15 or 16 digits"})
        acct = "".join(c for c in (r.get("account_number") or "") if c.isdigit()) or None
        rows.append(
            (uuid.uuid4(), name[:300], npwp, (r.get("bank_name") or "").strip() or None, acct)
        )
        if len(rows) > MAX_VENDORS:
            raise Invalid(f"at most {MAX_VENDORS} vendors")
    if errors:
        raise Invalid("some rows are invalid; nothing was changed", errors[:50])
    with conn.transaction():
        conn.execute("DELETE FROM vendors")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO vendors (id, name, npwp, bank_name, account_number) "
                "VALUES (%s, %s, %s, %s, %s)",
                rows,
            )
    return len(rows)


def list_vendors(conn: Conn) -> list[dict[str, Any]]:
    return [
        {**r, "account_number": mask(r["account_number"])}
        for r in conn.execute(
            "SELECT name, npwp, bank_name, account_number FROM vendors ORDER BY name"
        )
    ]


def system(conn: Conn, s: Settings) -> dict[str, Any]:
    uploads, cost = usage_today(conn)
    return {
        "model_available": s.model_available,
        "model_name": s.model_name,
        "demo_mode": s.demo_mode,
        "upload_cap_per_day": s.demo_daily_upload_cap,
        "cost_cap_usd_per_day": str(s.demo_daily_cost_cap_usd),
        "uploads_today": uploads,
        "cost_today_usd": str(cost),
        "webhook_configured": s.webhook_configured,
        "catena_enabled": s.catena_enabled,
        "max_upload_mb": s.max_upload_mb,
        "max_pages": s.max_pages,
    }
