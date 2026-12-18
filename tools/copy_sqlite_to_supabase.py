"""One-time copy of local SQLite data into Supabase Postgres (dry run by default)."""
import argparse
import sqlite3
import sys

import psycopg
from psycopg import sql

from app.config import settings
from app.database import db

TABLES = (
    "users",
    "meeting_accounts",
    "meetings",
    "folders",
    "folder_notes",
    "user_templates",
)


def _safe_error(exc: Exception) -> str:
    """Format an exception without exposing the DB URL or row-level DETAIL text."""
    msg = str(exc).splitlines()[0] if str(exc) else ""
    for secret in (
        settings.supabase_db_url,
        settings.supabase_service_role_key,
        settings.supabase_url,
    ):
        if secret:
            msg = msg.replace(secret, "<redacted>")
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__


def _sqlite_columns(src: sqlite3.Connection, table: str) -> list[str]:
    exists = src.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    if not exists:
        return []
    rows = src.execute(f'PRAGMA table_info("{table}")').fetchall()
    return [r[1] for r in rows]


def _pg_columns(pg_conn: psycopg.Connection, table: str) -> set[str]:
    rows = pg_conn.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = %s
        """,
        (table,),
    ).fetchall()
    return {r[0] for r in rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Copy local SQLite rows into Supabase Postgres (dry run unless --yes is passed)."
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Write rows to Supabase. Without this flag, only a dry run is performed.",
    )
    args = parser.parse_args(argv)

    if settings.db_provider.lower() != "supabase":
        print("Refusing to run: DB_PROVIDER must be set to 'supabase'.")
        return 1
    if not settings.supabase_db_url:
        print("Refusing to run: SUPABASE_DB_URL is not configured.")
        return 1

    sqlite_path = settings.db_file_path
    if not sqlite_path.exists():
        print(f"Refusing to run: SQLite file not found at {sqlite_path}")
        return 1

    # Ensure Supabase schema exists before copying.
    db.init_db()

    src_uri = f"{sqlite_path.resolve().as_uri()}?mode=ro"
    src_conn = sqlite3.connect(src_uri, uri=True)
    try:
        with psycopg.connect(settings.supabase_db_url, prepare_threshold=None) as pg_conn:
            for table in TABLES:
                try:
                    src_cols = _sqlite_columns(src_conn, table)
                    if not src_cols:
                        if args.yes:
                            print(f"{table}: 0 rows in SQLite, 0 rows now in Supabase (table missing in SQLite)")
                        else:
                            print(f"[DRY RUN] {table}: 0 rows would be copied (table missing in SQLite)")
                        continue

                    with pg_conn.transaction():
                        dst_cols = _pg_columns(pg_conn, table)
                        common_cols = [c for c in src_cols if c in dst_cols]
                        if not common_cols:
                            raise RuntimeError("No matching columns found between SQLite and Supabase.")

                        col_list_sqlite = ", ".join(f'"{c}"' for c in common_cols)
                        sqlite_count = src_conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]

                        if not args.yes:
                            print(f"[DRY RUN] {table}: {sqlite_count} row(s) would be copied")
                            continue

                        rows = src_conn.execute(f'SELECT {col_list_sqlite} FROM "{table}"').fetchall()
                        if rows:
                            insert_stmt = sql.SQL(
                                "INSERT INTO {table} ({cols}) VALUES ({vals}) ON CONFLICT DO NOTHING"
                            ).format(
                                table=sql.Identifier(table),
                                cols=sql.SQL(", ").join(sql.Identifier(c) for c in common_cols),
                                vals=sql.SQL(", ").join(sql.Placeholder() for _ in common_cols),
                            )
                            with pg_conn.cursor() as cur:
                                cur.executemany(insert_stmt, rows)

                        pg_count = pg_conn.execute(
                            sql.SQL("SELECT COUNT(*) FROM {table}").format(table=sql.Identifier(table))
                        ).fetchone()[0]
                        print(f"{table}: {sqlite_count} rows in SQLite, {pg_count} rows now in Supabase")
                except Exception as exc:
                    print(f"ERROR copying table '{table}': {_safe_error(exc)}")
                    return 1
    finally:
        src_conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
