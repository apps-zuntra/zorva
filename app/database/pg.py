"""Thin sqlite3-compatible wrapper over a psycopg pool, so Database runs unchanged on Supabase Postgres."""
import re
from pathlib import Path
from typing import Any

_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent.parent / "supabase" / "migrations"
_pool = None


def _get_pool(dsn: str):
    global _pool
    if _pool is None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        # prepare_threshold=None: required by Supabase's transaction pooler (port 6543).
        _pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
            open=True,
        )
    return _pool


class PgConnection:
    def __init__(self, dsn: str):
        self._pool = _get_pool(dsn)
        self._conn = self._pool.getconn()

    def execute(self, sql: str, params: tuple = ()):
        ignore = bool(re.search(r"INSERT OR IGNORE", sql, re.I))
        if ignore:
            sql = re.sub(r"INSERT OR IGNORE INTO", "INSERT INTO", sql, flags=re.I) + " ON CONFLICT DO NOTHING"
        return self._conn.execute(sql.replace("%", "%%").replace("?", "%s"), params)

    def __enter__(self) -> "PgConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()

    def close(self) -> None:
        try:
            self._conn.rollback()  # no-op if committed; clears any open read transaction
        finally:
            self._pool.putconn(self._conn)


def run_migrations(dsn: str) -> None:
    conn = PgConnection(dsn)
    try:
        for f in sorted(_MIGRATIONS_DIR.glob("*.sql")):
            conn._conn.execute(f.read_text(encoding="utf-8"))
        conn._conn.commit()
    finally:
        conn.close()
