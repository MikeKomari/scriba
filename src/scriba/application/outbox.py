"""Deliver outbox events: ERP webhook and Catena audit (ADR 0009).

At-least-once: every attempt carries the same event id. Webhook bodies are signed:
`X-Scriba-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>.<body>">` with WEBHOOK_SECRET.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from datetime import timedelta
from typing import Any

import httpx

from scriba.application.documents import Conn
from scriba.settings import Settings

log = logging.getLogger("scriba.outbox")
MAX_ATTEMPTS = {"webhook": 8, "catena": 5}


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def _retry_delay(attempt: int) -> timedelta:
    return timedelta(seconds=min(15 * 2 ** (attempt - 1), 3600))


def _send(s: Settings, http: httpx.Client, ev: dict[str, Any]) -> httpx.Response:
    body = json.dumps(ev["payload"], separators=(",", ":"), sort_keys=True).encode()
    ts = str(int(time.time()))
    if ev["target"] == "webhook":
        if not (s.webhook_url and s.webhook_secret):
            raise RuntimeError("webhook not configured")
        headers = {
            "Content-Type": "application/json",
            "X-Scriba-Event-Id": str(ev["id"]),
            "X-Scriba-Timestamp": ts,
            "X-Scriba-Signature": sign(s.webhook_secret.get_secret_value(), ts, body),
        }
        return http.post(s.webhook_url, content=body, headers=headers)
    if not (s.catena_endpoint and s.catena_api_key):
        raise RuntimeError("catena not configured")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {s.catena_api_key.get_secret_value()}",
        "Idempotency-Key": str(ev["id"]),
    }
    return http.post(s.catena_endpoint.rstrip("/") + "/events", content=body, headers=headers)


def deliver_once(conn: Conn, s: Settings, http: httpx.Client) -> bool:
    """Try one due event. Returns False when none is due."""
    with conn.transaction():
        ev = conn.execute(
            "SELECT * FROM outbox_events WHERE state = 'pending' AND run_after <= now() "
            "ORDER BY run_after LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if ev is None:
            return False
        attempt = int(ev["attempts"]) + 1
        status_code: int | None = None
        error: str | None = None
        try:
            resp = _send(s, http, ev)
            status_code = resp.status_code
            if not 200 <= resp.status_code < 300:
                error = f"HTTP {resp.status_code}"
        except (httpx.HTTPError, RuntimeError) as exc:
            error = type(exc).__name__ if isinstance(exc, httpx.HTTPError) else str(exc)
        conn.execute(
            "INSERT INTO webhook_deliveries (event_id, attempt, status_code, error) "
            "VALUES (%s, %s, %s, %s)",
            (ev["id"], attempt, status_code, error),
        )
        if error is None:
            conn.execute(
                "UPDATE outbox_events SET state = 'delivered', attempts = %s WHERE id = %s",
                (attempt, ev["id"]),
            )
            if ev["target"] == "webhook":
                conn.execute(
                    "UPDATE documents SET status = 'exported', exported_at = now(), "
                    "version = version + 1 "
                    "WHERE id = %s AND status IN ('auto_approved', 'approved')",
                    (ev["document_id"],),
                )
        else:
            dead = attempt >= MAX_ATTEMPTS[ev["target"]]
            conn.execute(
                "UPDATE outbox_events SET attempts = %s, state = %s, run_after = now() + %s "
                "WHERE id = %s",
                (attempt, "dead" if dead else "pending", _retry_delay(attempt), ev["id"]),
            )
            log.warning(
                "delivery failed",
                extra={
                    "event_id": str(ev["id"]),
                    "target": ev["target"],
                    "attempt": attempt,
                    "dead": dead,
                },
            )
    return True


def deliveries(conn: Conn, limit: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT w.event_id, e.document_id, e.target, w.attempt, w.status_code, w.error, w.at, "
        "e.state FROM webhook_deliveries w JOIN outbox_events e ON e.id = w.event_id "
        "ORDER BY w.id DESC LIMIT %s",
        (limit,),
    ).fetchall()
    return [
        {
            **r,
            "event_id": str(r["event_id"]),
            "document_id": str(r["document_id"]),
            "at": r["at"].isoformat(),
        }
        for r in rows
    ]
