"""Tests for booking and cancelling (service layer, real database).

All patients here are fictional and use example.com addresses.
"""

from datetime import timedelta

import pytest

from dental_booking.db import IntegrityErrors
from dental_booking.service import (
    ConflictError,
    NotFoundError,
    ValidationError,
    book_appointment,
    cancel_appointment,
    check_week,
)

MAYA = ("Maya Testsson", "maya.testsson@example.com")
OLLE = ("Olle Provsson", "olle.provsson@example.com")


def count(db, table: str) -> int:
    return db.query_one(f"SELECT COUNT(*) AS n FROM {table}")["n"]


def free_slot_ids(db, now) -> set[int]:
    """Ids of all free slots in week 34."""
    days = check_week(db, 2026, 34, None, now)["days"]
    return {s["slot_id"] for day in days for s in day["slots"]}


def test_booking_succeeds_and_slot_disappears(seeded, now, free_slot):
    """A booking returns its details, is stored, and removes the slot from availability."""
    slot_id = free_slot["slot_id"]
    assert slot_id in free_slot_ids(seeded, now)

    booking = book_appointment(seeded, slot_id, "  Maya   Testsson ", "Maya.Testsson@EXAMPLE.com", now)

    assert booking["status"] == "confirmed"
    assert isinstance(booking["booking_id"], int)
    assert (booking["date"], booking["time"], booking["dentist"]) == (
        free_slot["date"], free_slot["time"], free_slot["dentist"],
    )
    assert booking["patient_name"] == "Maya Testsson"  # whitespace tidied
    assert booking["patient_email"] == MAYA[1]  # email normalised to lower case

    assert slot_id not in free_slot_ids(seeded, now)
    stored = seeded.query_one("SELECT status, slot_id FROM bookings WHERE id = ?", (booking["booking_id"],))
    assert stored == {"status": "confirmed", "slot_id": slot_id}

    # The same patient booking again reuses their patient record (no duplicate).
    patients = count(seeded, "patients")
    other_slot = next(iter(free_slot_ids(seeded, now)))
    book_appointment(seeded, other_slot, *MAYA, now)
    assert count(seeded, "patients") == patients


def test_double_booking_is_prevented(seeded, now, free_slot):
    """A taken slot cannot be booked again, by the service or directly in the database."""
    slot_id = free_slot["slot_id"]
    first = book_appointment(seeded, slot_id, *MAYA, now)
    patients, bookings = count(seeded, "patients"), count(seeded, "bookings")

    with pytest.raises(ConflictError, match="already booked"):
        book_appointment(seeded, slot_id, *OLLE, now)

    # The failed attempt left nothing behind: no new booking, no new patient.
    assert count(seeded, "bookings") == bookings
    assert count(seeded, "patients") == patients
    confirmed = seeded.query(
        "SELECT id FROM bookings WHERE slot_id = ? AND status = 'confirmed'", (slot_id,)
    )
    assert [row["id"] for row in confirmed] == [first["booking_id"]]

    # Even code that bypasses the service is stopped by the database itself.
    patient_id = seeded.query_one("SELECT id FROM patients WHERE email = ?", (MAYA[1],))["id"]
    with pytest.raises(IntegrityErrors):
        seeded.execute(
            "INSERT INTO bookings (slot_id, patient_id, status, created_at) "
            "VALUES (?, ?, 'confirmed', ?)",
            (slot_id, patient_id, now.isoformat()),
        )


def test_cancel_frees_slot_and_allows_rebooking(seeded, now, free_slot):
    """Cancelling updates the booking, frees the slot, and the slot can be booked again."""
    slot_id = free_slot["slot_id"]
    booking = book_appointment(seeded, slot_id, *MAYA, now)
    booking_id = booking["booking_id"]

    cancelled = cancel_appointment(seeded, booking_id, "MAYA.TESTSSON@example.com", now)  # any case
    assert cancelled["status"] == "cancelled"
    assert (cancelled["date"], cancelled["time"]) == (free_slot["date"], free_slot["time"])

    row = seeded.query_one("SELECT status, cancelled_at FROM bookings WHERE id = ?", (booking_id,))
    assert row["status"] == "cancelled" and row["cancelled_at"] is not None
    assert slot_id in free_slot_ids(seeded, now)

    with pytest.raises(ConflictError, match="already cancelled"):
        cancel_appointment(seeded, booking_id, MAYA[1], now)

    rebooked = book_appointment(seeded, slot_id, *OLLE, now)
    assert rebooked["booking_id"] != booking_id
    history = seeded.query("SELECT status FROM bookings WHERE slot_id = ? ORDER BY id", (slot_id,))
    assert [h["status"] for h in history] == ["cancelled", "confirmed"]


def test_cancel_rejects_wrong_email_and_unknown_booking(seeded, now, free_slot):
    """Only the matching email can cancel, and errors do not reveal which bookings exist."""
    booking_id = book_appointment(seeded, free_slot["slot_id"], *MAYA, now)["booking_id"]

    with pytest.raises(NotFoundError) as wrong_email:
        cancel_appointment(seeded, booking_id, OLLE[1], now)
    with pytest.raises(NotFoundError) as unknown_id:
        cancel_appointment(seeded, 999_999, MAYA[1], now)
    assert str(wrong_email.value) == str(unknown_id.value)  # same message for both

    # The booking is still confirmed and the slot is still taken.
    row = seeded.query_one("SELECT status FROM bookings WHERE id = ?", (booking_id,))
    assert row["status"] == "confirmed"
    assert free_slot["slot_id"] not in free_slot_ids(seeded, now)


def test_input_validation_rejects_bad_values(seeded, now, free_slot):
    """Bad slot ids, names, emails (including real-looking ones) and dentists are refused."""
    slot_id = free_slot["slot_id"]
    bookings, patients = count(seeded, "bookings"), count(seeded, "patients")

    for bad_id in (0, -1, "7", True, None):
        with pytest.raises(ValidationError, match="slot_id"):
            book_appointment(seeded, bad_id, *MAYA, now)

    for bad_name in ("", "   ", "A", "x" * 101, None):
        with pytest.raises(ValidationError, match="name"):
            book_appointment(seeded, slot_id, bad_name, MAYA[1], now)

    bad_emails = (
        "", "not-an-email", "real.person@mail.invalid", "someone@example.org",
        "x@example.com.evil.org", "a b@example.com", "@example.com", None,
    )
    for bad_email in bad_emails:
        with pytest.raises(ValidationError, match="example.com"):
            book_appointment(seeded, slot_id, MAYA[0], bad_email, now)
        with pytest.raises(ValidationError, match="example.com"):
            cancel_appointment(seeded, 1, bad_email, now)

    for bad_id in (0, -1, "1"):
        with pytest.raises(ValidationError, match="booking_id"):
            cancel_appointment(seeded, bad_id, MAYA[1], now)

    with pytest.raises(NotFoundError, match="does not exist"):
        book_appointment(seeded, 999_999, *MAYA, now)
    with pytest.raises(ValidationError, match="Unknown dentist"):
        check_week(seeded, 2026, 34, "Dr. Nobody", now)

    # Nothing invalid was stored.
    assert (count(seeded, "bookings"), count(seeded, "patients")) == (bookings, patients)


def test_past_slots_and_out_of_window_weeks_are_rejected(seeded, now):
    """Slots that have started cannot be booked; weeks outside the window are refused."""
    def slot_at(day: str, start: str) -> int:
        row = seeded.query_one(
            "SELECT id FROM slots WHERE slot_date = ? AND start_time = ?", (day, start)
        )
        return row["id"]

    # "now" is Monday 10 Aug 09:00: earlier slots and the one starting now are gone.
    for start in ("08:00", "09:00"):
        with pytest.raises(ValidationError, match="already started"):
            book_appointment(seeded, slot_at("2026-08-10", start), *MAYA, now)
    assert book_appointment(seeded, slot_at("2026-08-10", "09:30"), *MAYA, now)["status"] == "confirmed"

    # The same applies when time moves on: a slot is closed once it has started.
    slot_id = slot_at("2026-08-11", "10:30")
    just_after = now + timedelta(days=1, hours=1, minutes=31)  # Tue 10:31
    with pytest.raises(ValidationError, match="already started"):
        book_appointment(seeded, slot_id, *MAYA, just_after)

    # Weeks: must exist, must not be over, and must be within the 3-month window.
    for year, week in ((2026, 0), (2026, 54), (2027, 53)):  # 2027 has only 52 ISO weeks
        with pytest.raises(ValidationError, match="does not exist"):
            check_week(seeded, year, week, None, now)
    with pytest.raises(ValidationError, match="in the past"):
        check_week(seeded, 2026, 32, None, now)
    assert check_week(seeded, 2026, 45, None, now)["week"] == 45  # ends on the last bookable day
    with pytest.raises(ValidationError, match="beyond the booking window"):
        check_week(seeded, 2026, 46, None, now)
