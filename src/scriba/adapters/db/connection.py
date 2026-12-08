"""PostgreSQL connections (psycopg 3) and schema migrations."""

from __future__ import annotations

from importlib import resources

import psycopg
from psycopg.rows import dict_row

_LOCK_ID = 7_301_955  # advisory lock: one migrator at a time


def connect(url: str, autocommit: bool = False) -> psycopg.Connection[dict[str, object]]:
    return psycopg.connect(url, autocommit=autocommit, row_factory=dict_row)


def migrate(url: str) -> list[str]:
    """Apply pending migrations in order. Safe to run from several processes at once."""
    applied: list[str] = []
    files = sorted(
        (f for f in resources.files("scriba.adapters.db.migrations").iterdir()
         if f.name.endswith(".sql")),
        key=lambda f: f.name,
    )  # fmt: skip
    with connect(url) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_ID,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
            )
            done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
            conn.commit()
            for f in files:
                if f.name in done:
                    continue
                with conn.transaction():
                    conn.execute(f.read_text(encoding="utf-8").encode())
                    conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.name,))
                applied.append(f.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_ID,))
            conn.commit()
    return applied
