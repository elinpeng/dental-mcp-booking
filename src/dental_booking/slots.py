"""Rolling generation of bookable appointment slots.

`ensure_slots` fills the database with 30-minute slots for every dentist from
today until the end of the booking window (about three months). It can be run
as often as you like: it only adds missing days and never touches existing
slots or bookings.
"""

from datetime import date, datetime, timedelta

from dental_booking.config import (
    BOOKING_WINDOW_DAYS,
    CLOSING_TIME,
    LUNCH_START,
    OPEN_WEEKDAYS,
    OPENING_TIME,
    SLOT_MINUTES,
)
from dental_booking.db import Database


def slot_start_times() -> list[str]:
    """Start times of one clinic day as 'HH:MM', skipping the lunch slot."""
    times = []
    current = datetime.combine(date.today(), OPENING_TIME)
    closing = datetime.combine(date.today(), CLOSING_TIME)
    while current < closing:
        if current.time() != LUNCH_START:
            times.append(current.strftime("%H:%M"))
        current += timedelta(minutes=SLOT_MINUTES)
    return times


def window_end(now: datetime) -> date:
    """Last date (inclusive) that can be booked."""
    return now.date() + timedelta(days=BOOKING_WINDOW_DAYS)


def ensure_slots(db: Database, now: datetime) -> int:
    """Create any missing slots in the booking window. Returns how many were added."""
    start, end = now.date(), window_end(now)

    # One query tells us which (dentist, day) pairs already have slots,
    # so a repeat call with nothing to do costs a single SELECT.
    existing = {
        (row["dentist_id"], row["slot_date"])
        for row in db.query(
            "SELECT DISTINCT dentist_id, slot_date FROM slots "
            "WHERE slot_date BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat()),
        )
    }
    dentist_ids = [row["id"] for row in db.query("SELECT id FROM dentists ORDER BY id")]
    times = slot_start_times()

    added = 0
    with db.transaction():
        day = start
        while day <= end:
            if day.weekday() in OPEN_WEEKDAYS:
                for dentist_id in dentist_ids:
                    if (dentist_id, day.isoformat()) in existing:
                        continue
                    for start_time in times:
                        # ON CONFLICT DO NOTHING: a slot that exists is left untouched.
                        added += db.execute(
                            "INSERT INTO slots (dentist_id, slot_date, start_time) "
                            "VALUES (?, ?, ?) "
                            "ON CONFLICT (dentist_id, slot_date, start_time) DO NOTHING",
                            (dentist_id, day.isoformat(), start_time),
                        )
            day += timedelta(days=1)
    return added
