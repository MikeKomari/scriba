"""`python -m scriba.entrypoints.worker`: runs jobs and delivers outbox events (ADR 0005, 0009)."""

from __future__ import annotations

import logging
import signal
import time
from functools import cache
from types import FrameType

import httpx
import psycopg

from scriba import logs
from scriba.adapters.db.connection import connect, migrate
from scriba.adapters.files.store import FileStore
from scriba.adapters.model.client import ChatCompletionsModel, TextModel
from scriba.application.outbox import deliver_once
from scriba.application.processing import run_once
from scriba.domain.confidence import load_confidence_rules
from scriba.domain.tax import load_tax_rules
from scriba.settings import get_settings

log = logging.getLogger("scriba.worker")
_stop = False


def _on_signal(signum: int, _frame: FrameType | None) -> None:
    global _stop
    _stop = True
    log.info("stopping after the current step", extra={"signal": signum})


def main() -> None:
    logs.setup()
    s = get_settings()
    migrate(s.database_url)
    store = FileStore(s.storage_dir)
    tax, rules = load_tax_rules(), load_confidence_rules()

    @cache
    def model() -> TextModel | None:
        return ChatCompletionsModel.from_settings(s) if s.model_available else None

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    log.info("worker started", extra={"model_available": s.model_available})
    http = httpx.Client(timeout=10.0)
    conn = None
    while not _stop:
        try:
            if conn is None or conn.closed:
                conn = connect(s.database_url)
            busy = run_once(conn, store, s, model, tax, rules)
            busy = deliver_once(conn, s, http) or busy
        except psycopg.OperationalError:
            log.warning("database unavailable; retrying")
            conn = None
            time.sleep(min(s.worker_poll_seconds * 5, 10))
            continue
        if not busy:
            time.sleep(s.worker_poll_seconds)
    http.close()
    if conn is not None:
        conn.close()


if __name__ == "__main__":
    main()
