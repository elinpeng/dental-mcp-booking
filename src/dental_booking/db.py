"""Small database layer shared by SQLite and PostgreSQL.

All SQL in the project is written once, using `?` placeholders. For PostgreSQL
the placeholders are translated to `%s` here. No ORM: callers write plain SQL.

Connections run in autocommit mode. Use `with db.transaction():` to group
several statements so they succeed or fail together.
"""

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from dental_booking.config import Settings, get_settings

# Raised by either database when a UNIQUE / FOREIGN KEY / CHECK rule is broken.
IntegrityErrors = (sqlite3.IntegrityError, psycopg.IntegrityError)

_SCHEMA_FILES = {
    "sqlite": "schema_sqlite.sql",
    "postgres": "schema_postgres.sql",
}


class Database:
    def __init__(self, conn: Any, backend: str) -> None:
        self._conn = conn
        self.backend = backend

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.backend == "postgres" else sql

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        """Run a statement and return all result rows as dicts."""
        cur = self._conn.execute(self._sql(sql), params)
        if cur.description is None:  # statement returns no rows (INSERT, UPDATE...)
            return []
        return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        """Run a statement and return the first row as a dict, or None."""
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Run a statement and return the number of affected rows."""
        return self._conn.execute(self._sql(sql), params).rowcount

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Commit if the block succeeds, roll back if it raises."""
        if self.backend == "sqlite":
            self._conn.execute("BEGIN")
            try:
                yield
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")
        else:
            with self._conn.transaction():
                yield

    def run_script(self, script: str) -> None:
        """Run several SQL statements (used for the schema files)."""
        if self.backend == "sqlite":
            self._conn.executescript(script)
        else:
            self._conn.execute(script)

    def close(self) -> None:
        self._conn.close()


def connect(settings: Settings | None = None) -> Database:
    """Open a connection to the backend chosen in the settings."""
    settings = settings or get_settings()
    if settings.db_backend == "sqlite":
        path = Path(settings.sqlite_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None -> autocommit; transactions are explicit (see above).
        conn = sqlite3.connect(path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")  # SQLite ignores FKs unless enabled
        return Database(conn, "sqlite")

    # autocommit + dict rows: the same behaviour as the SQLite connection above.
    conn = psycopg.connect(
        settings.database_url, autocommit=True, row_factory=dict_row, connect_timeout=5
    )
    return Database(conn, "postgres")


def init_schema(db: Database) -> None:
    """Create the tables if they do not exist yet (safe to run repeatedly)."""
    schema_file = Path(__file__).with_name(_SCHEMA_FILES[db.backend])
    db.run_script(schema_file.read_text())
