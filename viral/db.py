"""Thin database layer supporting SQLite (dev/tests) and Postgres (Neon).

Design goals:
- One small API that works the same on both dialects.
- All timestamps are ISO-8601 UTC strings stored in TEXT columns.
- Callers write SQL with ``?`` placeholders; they are translated for Postgres.

Typical use::

    db = Database("sqlite:///viral.db")
    db.init_schema()
    with db.connect() as conn:
        row = db.fetchone(conn, "SELECT * FROM jobs WHERE status = ?", ("pending",))
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Iterator, List, Sequence

from .schema import schema_statements


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def utcnow_iso() -> str:
    """Return the canonical UTC timestamp string used across the schema."""
    return utcnow().isoformat()


def parse_ts(value: str | None) -> datetime | None:
    """Parse an ISO timestamp into an aware UTC datetime."""
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Database:
    def __init__(self, url: str | None = None):
        self.url = url or os.getenv("DATABASE_URL", "sqlite:///viral.db")
        if self.url.startswith(("postgres://", "postgresql://")):
            self.dialect = "postgres"
        elif self.url.startswith("sqlite"):
            self.dialect = "sqlite"
        else:
            raise ValueError(f"Unsupported DATABASE_URL: {self.url}")

    # -- connection management ------------------------------------------------

    def _sqlite_path(self) -> str:
        # sqlite:///relative.db  ->  relative.db
        # sqlite:////abs/path.db ->  /abs/path.db
        prefix = "sqlite:///"
        if not self.url.startswith(prefix):
            raise ValueError(f"Invalid sqlite URL: {self.url}")
        return self.url[len(prefix):]

    @contextlib.contextmanager
    def connect(self) -> Iterator[Any]:
        if self.dialect == "postgres":
            import psycopg
            from psycopg.rows import dict_row

            conn = psycopg.connect(self.url, row_factory=dict_row)
        else:
            conn = sqlite3.connect(self._sqlite_path(), timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")

        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # -- SQL helpers ----------------------------------------------------------

    def _sql(self, sql: str) -> str:
        if self.dialect == "postgres":
            return sql.replace("?", "%s")
        return sql

    def execute(self, conn: Any, sql: str, params: Sequence[Any] = ()) -> Any:
        return conn.execute(self._sql(sql), tuple(params))

    def fetchone(self, conn: Any, sql: str, params: Sequence[Any] = ()) -> Dict[str, Any] | None:
        cur = self.execute(conn, sql, params)
        row = cur.fetchone()
        return _as_dict(row) if row is not None else None

    def fetchall(self, conn: Any, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        cur = self.execute(conn, sql, params)
        return [_as_dict(row) for row in cur.fetchall()]

    def insert(self, conn: Any, table: str, data: Dict[str, Any]) -> int:
        """Insert a row and return its new integer id."""
        columns = list(data.keys())
        values = [data[c] for c in columns]
        placeholders = ", ".join("?" for _ in columns)
        col_sql = ", ".join(columns)
        sql = f"INSERT INTO {table} ({col_sql}) VALUES ({placeholders})"
        if self.dialect == "postgres":
            row = conn.execute(self._sql(sql) + " RETURNING id", tuple(values)).fetchone()
            return int(row["id"])
        cur = conn.execute(sql, tuple(values))
        return int(cur.lastrowid)

    # -- schema ---------------------------------------------------------------

    def init_schema(self) -> None:
        statements = schema_statements(self.dialect)
        with self.connect() as conn:
            for stmt in statements:
                conn.execute(stmt)

    def table_names(self) -> List[str]:
        if self.dialect == "postgres":
            sql = "SELECT tablename AS name FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        else:
            sql = "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        with self.connect() as conn:
            rows = self.fetchall(conn, sql)
        return [r["name"] for r in rows]


def _as_dict(row: Any) -> Dict[str, Any]:
    if isinstance(row, dict):
        return row
    # sqlite3.Row
    if hasattr(row, "keys"):
        return {k: row[k] for k in row.keys()}
    raise TypeError(f"Cannot convert row of type {type(row)!r}")
