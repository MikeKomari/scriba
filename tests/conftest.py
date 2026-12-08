"""Shared fixtures. Database tests need PostgreSQL at SCRIBA_TEST_DATABASE_URL
(default: the local Compose database, schema reset per test); they skip if it is down."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

from scriba.adapters.db.connection import connect, migrate

TEST_DB = os.environ.get(
    "SCRIBA_TEST_DATABASE_URL", "postgresql://scriba:scriba@localhost:5432/scriba_test"
)
TABLES = (
    "webhook_deliveries, outbox_events, corrections, reviews, ocr_words, trace_steps, "
    "extractions, jobs, audit_log, documents, vendors, usage_daily"
)


@pytest.fixture(scope="session")
def database_url() -> str:
    try:
        with psycopg.connect(TEST_DB, connect_timeout=2):
            pass
    except psycopg.OperationalError:
        if os.environ.get("SCRIBA_REQUIRE_DB"):
            raise  # CI must never skip the integration tests silently
        pytest.skip("PostgreSQL test database not reachable")
    migrate(TEST_DB)
    return TEST_DB


@pytest.fixture
def conn(database_url: str) -> Iterator[psycopg.Connection[dict[str, Any]]]:
    with connect(database_url) as c:
        c.execute(f"TRUNCATE {TABLES} CASCADE")
        c.commit()
        yield c


@pytest.fixture
def storage(tmp_path: Path) -> Path:
    return tmp_path / "storage"
