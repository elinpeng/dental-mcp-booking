"""Fictional demo data: two dentists, six patients and some existing bookings.

PRIVACY: everything here is synthetic. The names are invented and every email
uses example.com, a domain reserved for documentation that cannot receive mail.
No real patient information or medical records are used anywhere in this project.

Bookings are created relative to today, so a demo always shows realistic
partially booked and fully booked days.
"""

from datetime import datetime, timedelta

from dental_booking.config import OPEN_WEEKDAYS
from dental_booking.db import Database
from dental_booking.slots import ensure_slots

DENTISTS = ["Dr. Anna Lindqvist", "Dr. Erik Johansson"]

PATIENTS = [
    ("Maja Svensson", "maja.svensson@example.com"),
    ("Oskar Berg", "oskar.berg@example.com"),
    ("Elsa Nilsson", "elsa.nilsson@example.com"),
    ("Lucas Andersson", "lucas.andersson@example.com"),
    ("Alma Karlsson", "alma.karlsson@example.com"),
    ("Noah Eriksson", "noah.eriksson@example.com"),
]

DEMO_DAYS = 8  # number of upcoming open days that receive demo bookings


def seed_reference_data(db: Database) -> None:
    """Insert the dentists and patients (skips ones that already exist)."""
    with db.transaction():
        for name in DENTISTS:
            db.execute(
                "INSERT INTO dentists (name) VALUES (?) ON CONFLICT (name) DO NOTHING",
                (name,),
            )
        for name, email in PATIENTS:
            db.execute(
                "INSERT INTO patients (name, email) VALUES (?, ?) "
                "ON CONFLICT (email) DO NOTHING",
                (name, email),
            )


def _demo_days(now: datetime) -> list[str]:
    """The next few open (Monday-Friday) dates, starting tomorrow."""
    days, day = [], now.date() + timedelta(days=1)
    while len(days) < DEMO_DAYS:
        if day.weekday() in OPEN_WEEKDAYS:
            days.append(day.isoformat())
        day += timedelta(days=1)
    return days


def seed_bookings(db: Database, now: datetime) -> int:
    """Create demo bookings. Does nothing if any booking already exists."""
    if db.query_one("SELECT id FROM bookings LIMIT 1"):
        return 0

    patient_ids = [r["id"] for r in db.query("SELECT id FROM patients ORDER BY id")]
    first_dentist = db.query_one("SELECT MIN(id) AS id FROM dentists")["id"]
    created_at = now.isoformat(timespec="seconds")

    booked = 0
    with db.transaction():
        for index, day in enumerate(_demo_days(now)):
            slots = db.query(
                "SELECT id, dentist_id FROM slots WHERE slot_date = ? "
                "ORDER BY start_time, dentist_id",
                (day,),
            )
            for position, slot in enumerate(slots):
                if index == 0:
                    wanted = position % 4 == 0  # lightly booked
                elif index == 1:
                    wanted = True  # fully booked: every slot of both dentists
                elif index == 2:
                    # half booked: every other time slot, for both dentists
                    wanted = (position // 2) % 2 == 0
                elif index == 3:
                    wanted = slot["dentist_id"] == first_dentist  # one dentist full
                else:
                    wanted = position % 5 == index % 5  # a few bookings
                if wanted:
                    db.execute(
                        "INSERT INTO bookings (slot_id, patient_id, status, created_at) "
                        "VALUES (?, ?, 'confirmed', ?)",
                        (slot["id"], patient_ids[booked % len(patient_ids)], created_at),
                    )
                    booked += 1
    return booked


def seed(db: Database, now: datetime) -> None:
    """Full demo setup: reference data, rolling slots, then demo bookings."""
    seed_reference_data(db)
    ensure_slots(db, now)
    seed_bookings(db, now)
