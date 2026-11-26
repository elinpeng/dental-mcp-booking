"""Settings for the booking tools.

Database settings come from environment variables so the same code can run on
SQLite (default, no setup) or PostgreSQL. The clinic schedule is fixed
constants, because this is a simulated clinic.
"""

import os
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

# Project root = two levels above this file (src/dental_booking/config.py).
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# --- Clinic schedule (fictional) -------------------------------------------
OPENING_TIME = time(8, 0)
CLOSING_TIME = time(17, 0)
LUNCH_START = time(12, 0)  # one 30-minute slot (12:00-12:30) is not bookable
SLOT_MINUTES = 30
OPEN_WEEKDAYS = (0, 1, 2, 3, 4)  # Monday=0 ... Friday=4; weekends are closed
BOOKING_WINDOW_DAYS = 90  # rolling window of about three months


@dataclass(frozen=True)
class Settings:
    db_backend: str  # "sqlite" or "postgres"
    sqlite_path: Path
    database_url: str
    timezone: str


def clinic_now(settings: Settings) -> datetime:
    """Current time in the clinic's time zone (tests pass a fixed time instead)."""
    return datetime.now(ZoneInfo(settings.timezone))


def get_settings() -> Settings:
    """Read settings from the environment, falling back to safe defaults."""
    backend = os.environ.get("DB_BACKEND", "sqlite").lower()
    if backend not in ("sqlite", "postgres"):
        raise ValueError(f"DB_BACKEND must be 'sqlite' or 'postgres', got {backend!r}")
    return Settings(
        db_backend=backend,
        sqlite_path=Path(
            os.environ.get("SQLITE_PATH", PROJECT_ROOT / "data" / "dental.db")
        ),
        # No username or password in the code: set DATABASE_URL for your own server.
        database_url=os.environ.get("DATABASE_URL", "postgresql://localhost:5432/dental"),
        timezone=os.environ.get("CLINIC_TIMEZONE", "Europe/Stockholm"),
    )
