"""Test for rolling slot generation and the demo seed data."""

from datetime import date, timedelta

from dental_booking.config import BOOKING_WINDOW_DAYS
from dental_booking.seed import DENTISTS, seed, seed_bookings, seed_reference_data
from dental_booking.slots import ensure_slots

SLOTS_PER_DENTIST_PER_DAY = 17  # 08:00-17:00 in 30 min steps = 18, minus lunch


def count_weekdays(start: date, days_after: int) -> int:
    """Number of Monday-Friday dates from `start` up to `days_after` days later."""
    return sum(
        1
        for offset in range(days_after + 1)
        if (start + timedelta(days=offset)).weekday() < 5
    )


def test_ensure_slots_is_idempotent_and_keeps_bookings(db, now):
    """Slots follow the clinic schedule; re-running never changes existing data."""
    # 1. The schedule: Mon-Fri only, 08:00-16:30, no lunch slot, inside the window.
    seed_reference_data(db)
    added = ensure_slots(db, now)
    weekdays = count_weekdays(now.date(), BOOKING_WINDOW_DAYS)
    assert added == weekdays * len(DENTISTS) * SLOTS_PER_DENTIST_PER_DAY

    rows = db.query("SELECT slot_date, start_time FROM slots")
    assert all(date.fromisoformat(r["slot_date"]).weekday() < 5 for r in rows)
    times = {r["start_time"] for r in rows}
    assert "12:00" not in times
    assert min(times) == "08:00" and max(times) == "16:30"
    assert len(times) == SLOTS_PER_DENTIST_PER_DAY
    last_day = max(r["slot_date"] for r in rows)
    assert last_day <= (now.date() + timedelta(days=BOOKING_WINDOW_DAYS)).isoformat()

    # 2. Demo bookings exist, and seeding a second time adds nothing.
    seed(db, now)
    bookings_query = "SELECT id, slot_id, patient_id, status FROM bookings ORDER BY id"
    bookings_before = db.query(bookings_query)
    assert bookings_before
    assert seed_bookings(db, now) == 0
    slots_before = db.query_one("SELECT COUNT(*) AS n FROM slots")["n"]

    # 3. Same moment again: nothing to add.
    assert ensure_slots(db, now) == 0
    assert db.query_one("SELECT COUNT(*) AS n FROM slots")["n"] == slots_before

    # 4. One week later the window moves: only the new weekdays are created.
    added = ensure_slots(db, now + timedelta(days=7))
    assert added == 5 * len(DENTISTS) * SLOTS_PER_DENTIST_PER_DAY
    assert db.query_one("SELECT COUNT(*) AS n FROM slots")["n"] == slots_before + added

    # 5. Existing bookings are untouched.
    assert db.query(bookings_query) == bookings_before
