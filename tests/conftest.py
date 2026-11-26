"""Shared pytest fixtures.

Every test receives a fresh, empty database through the `db` fixture. The
`backend` fixture is parametrized, so every test runs once on SQLite and once on
PostgreSQL.

PostgreSQL: if the DATABASE_URL environment variable is set, the tests use that
server. Otherwise `pgserver` (a dev dependency that bundles real PostgreSQL
binaries, no Docker needed) starts a throwaway server for the test session.
Each test runs inside its own temporary schema that is dropped afterwards, so
tests never touch other data in the database.
"""

import os
import tempfile
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from dental_booking.config import Settings
from dental_booking.db import Database, connect, init_schema
from dental_booking.seed import seed
from dental_booking.service import check_week


@pytest.fixture(scope="session")
def postgres_url():
    """Connection URL of a PostgreSQL server for the whole test session."""
    if os.environ.get("DATABASE_URL"):
        yield os.environ["DATABASE_URL"]
        return

    try:
        import pgserver
    except ImportError:
        pytest.skip("PostgreSQL tests need `pgserver` (uv sync) or DATABASE_URL.")
    # mkdtemp keeps the path short: macOS limits unix socket paths to ~100 characters.
    server = pgserver.get_server(tempfile.mkdtemp(prefix="dental_pg_"), cleanup_mode="delete")
    try:
        yield server.get_uri()
    finally:
        server.cleanup()


@pytest.fixture(params=["sqlite", "postgres"])
def backend(request) -> str:
    return request.param


@pytest.fixture
def settings(backend, tmp_path, request) -> Settings:
    """Connection settings for the backend under test (fresh and isolated per test)."""
    if backend == "sqlite":
        yield Settings("sqlite", tmp_path / "test.db", "", "Europe/Stockholm")
        return

    base_url = request.getfixturevalue("postgres_url")  # only started for PostgreSQL runs
    admin = psycopg.connect(base_url, autocommit=True, connect_timeout=5)
    schema = f"test_{uuid.uuid4().hex[:12]}"
    admin.execute(f"CREATE SCHEMA {schema}")
    # Every connection made with this URL uses the temporary schema.
    url = make_conninfo(base_url, options=f"-c search_path={schema}")
    try:
        yield Settings("postgres", tmp_path / "unused.db", url, "Europe/Stockholm")
    finally:
        admin.execute(f"DROP SCHEMA {schema} CASCADE")
        admin.close()


@pytest.fixture
def db(settings) -> Database:
    database = connect(settings)
    init_schema(database)
    yield database
    database.close()


@pytest.fixture
def now() -> datetime:
    """A fixed 'current time' so results never depend on the real date.

    Monday 10 August 2026, 09:00 (ISO week 33). Week 34 (17-23 August) is
    therefore the following week.
    """
    return datetime(2026, 8, 10, 9, 0, tzinfo=ZoneInfo("Europe/Stockholm"))


@pytest.fixture
def seeded(db, now) -> Database:
    """The database filled with the fictional demo clinic (slots and bookings)."""
    seed(db, now)
    return db


@pytest.fixture
def free_slot(seeded, now) -> dict:
    """A free slot in week 34 (17-23 August 2026), with its date added."""
    monday = check_week(seeded, 2026, 34, None, now)["days"][0]
    assert monday["status"] == "available"
    return {**monday["slots"][0], "date": monday["date"]}
