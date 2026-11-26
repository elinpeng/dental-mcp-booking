"""Booking rules. The MCP tools in server.py are thin wrappers around this module.

All functions take the database and the current time as arguments, so tests can
control time instead of depending on the real clock.
"""

import re
from datetime import date, datetime, timedelta
from typing import Any

from dental_booking.db import Database, IntegrityErrors
from dental_booking.slots import window_end

# PRIVACY: this is a simulated system. Only fictional example.com addresses are
# accepted, so real patient contact details can never be stored.
EMAIL_PATTERN = re.compile(r"^[a-z0-9._%+-]+@example\.com$")
MAX_EMAIL_LENGTH = 254
MIN_NAME_LENGTH, MAX_NAME_LENGTH = 2, 100

WEEKDAY_NAMES = (
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
)


class BookingError(Exception):
    """Base class for errors whose message is safe to show to the user."""


class ValidationError(BookingError):
    """The input is not acceptable (bad week, bad email, slot already started, ...)."""


class NotFoundError(BookingError):
    """The slot or booking does not exist (or the details do not match)."""


class ConflictError(BookingError):
    """The action clashes with the current state (slot taken, already cancelled)."""


def _slot_start(slot_date: str, start_time: str, now: datetime) -> datetime:
    """Slot start as a timezone-aware datetime (clinic time zone = now's zone)."""
    return datetime.fromisoformat(f"{slot_date}T{start_time}").replace(tzinfo=now.tzinfo)


def _find_dentist_id(db: Database, dentist: str) -> int:
    row = db.query_one("SELECT id FROM dentists WHERE LOWER(name) = LOWER(?)", (dentist,))
    if row is None:
        known = ", ".join(r["name"] for r in db.query("SELECT name FROM dentists ORDER BY name"))
        raise ValidationError(f"Unknown dentist {dentist!r}. Available dentists: {known}.")
    return row["id"]


def _week_dates(year: int, week: int, now: datetime) -> list[date]:
    """The 7 dates (Monday-Sunday) of an ISO week, after checking the week is bookable."""
    try:
        monday = date.fromisocalendar(year, week, 1)
    except ValueError:
        raise ValidationError(
            f"Week {week} does not exist in {year}. Use an ISO week number (1-53; "
            "not every year has week 53)."
        ) from None
    sunday = monday + timedelta(days=6)
    if sunday < now.date():
        raise ValidationError(f"Week {week} of {year} is in the past.")
    last_bookable = window_end(now)
    if monday > last_bookable:
        raise ValidationError(
            f"Week {week} of {year} is beyond the booking window "
            f"(the last bookable date is {last_bookable.isoformat()})."
        )
    return [monday + timedelta(days=i) for i in range(7)]


def check_week(
    db: Database,
    year: int,
    week: int,
    dentist: str | None,
    now: datetime,
) -> dict[str, Any]:
    """Free appointment slots for an ISO week, grouped by day (Monday-Sunday).

    Every day of the week is returned with a status:
      available    at least one free slot
      fully_booked slots exist but all are taken
      closed       the clinic has no slots that day (weekend)
      past         the day (or what is left of today) is over
    """
    days = _week_dates(year, week, now)

    dentist = (dentist or "").strip() or None
    sql = (
        "SELECT s.id AS slot_id, s.slot_date, s.start_time, d.name AS dentist, "
        "       b.id AS booking_id "
        "FROM slots s "
        "JOIN dentists d ON d.id = s.dentist_id "
        "LEFT JOIN bookings b ON b.slot_id = s.id AND b.status = 'confirmed' "
        "WHERE s.slot_date BETWEEN ? AND ? "
    )
    params: list[Any] = [days[0].isoformat(), days[-1].isoformat()]
    if dentist:
        sql += "AND s.dentist_id = ? "
        params.append(_find_dentist_id(db, dentist))
    sql += "ORDER BY s.slot_date, s.start_time, d.name"
    rows = db.query(sql, params)

    result_days = []
    for day in days:
        day_rows = [r for r in rows if r["slot_date"] == day.isoformat()]
        # Slots that have not started yet; the rest of today is already "past".
        upcoming = [
            r for r in day_rows if _slot_start(r["slot_date"], r["start_time"], now) > now
        ]
        free = [r for r in upcoming if r["booking_id"] is None]

        if day < now.date():
            status = "past"
        elif not day_rows:
            status = "closed"
        elif free:
            status = "available"
        elif upcoming:
            status = "fully_booked"
        else:
            status = "past"

        result_days.append(
            {
                "date": day.isoformat(),
                "weekday": WEEKDAY_NAMES[day.weekday()],
                "status": status,
                "slots": [
                    {"slot_id": r["slot_id"], "time": r["start_time"], "dentist": r["dentist"]}
                    for r in free
                ]
                if status == "available"
                else [],
            }
        )
    return {"year": year, "week": week, "days": result_days}


# --- Booking and cancelling ---------------------------------------------------


def _validate_id(value: Any, label: str) -> int:
    # bool is a subclass of int in Python, so exclude it explicitly.
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValidationError(f"{label} must be a positive whole number.")
    return value


def _validate_email(email: Any) -> str:
    cleaned = email.strip().lower() if isinstance(email, str) else ""
    if len(cleaned) > MAX_EMAIL_LENGTH or not EMAIL_PATTERN.match(cleaned):
        raise ValidationError(
            "Email must be a fictional address ending in @example.com. This is a "
            "simulated system: do not enter real patient information."
        )
    return cleaned


def _validate_name(name: Any) -> str:
    cleaned = " ".join(name.split()) if isinstance(name, str) else ""
    if not MIN_NAME_LENGTH <= len(cleaned) <= MAX_NAME_LENGTH:
        raise ValidationError(
            f"Patient name must be {MIN_NAME_LENGTH}-{MAX_NAME_LENGTH} characters. "
            "Use a fictional name."
        )
    return cleaned


def book_appointment(
    db: Database,
    slot_id: int,
    patient_name: str,
    patient_email: str,
    now: datetime,
) -> dict[str, Any]:
    """Book a free slot for a (fictional) patient and return the booking details."""
    slot_id = _validate_id(slot_id, "slot_id")
    name = _validate_name(patient_name)
    email = _validate_email(patient_email)

    slot = db.query_one(
        "SELECT s.slot_date, s.start_time, d.name AS dentist "
        "FROM slots s JOIN dentists d ON d.id = s.dentist_id WHERE s.id = ?",
        (slot_id,),
    )
    if slot is None:
        raise NotFoundError(f"Slot {slot_id} does not exist.")
    if _slot_start(slot["slot_date"], slot["start_time"], now) <= now:
        raise ValidationError("This slot has already started and can no longer be booked.")

    # The patient and the booking are saved together or not at all. If the slot is
    # taken, the database rejects the insert (partial unique index on bookings) and
    # the transaction rolls back. This also holds when two requests arrive at once.
    try:
        with db.transaction():
            patient = db.query_one(
                "INSERT INTO patients (name, email) VALUES (?, ?) "
                "ON CONFLICT (email) DO UPDATE SET name = excluded.name "
                "RETURNING id",
                (name, email),
            )
            booking = db.query_one(
                "INSERT INTO bookings (slot_id, patient_id, status, created_at) "
                "VALUES (?, ?, 'confirmed', ?) RETURNING id",
                (slot_id, patient["id"], now.isoformat(timespec="seconds")),
            )
    except IntegrityErrors:
        raise ConflictError(
            f"Slot {slot_id} is already booked. Please choose another slot."
        ) from None

    return {
        "booking_id": booking["id"],
        "status": "confirmed",
        "date": slot["slot_date"],
        "time": slot["start_time"],
        "dentist": slot["dentist"],
        "patient_name": name,
        "patient_email": email,
    }


def cancel_appointment(
    db: Database,
    booking_id: int,
    patient_email: str,
    now: datetime,
) -> dict[str, Any]:
    """Cancel a booking. The email must match the one used when booking."""
    booking_id = _validate_id(booking_id, "booking_id")
    email = _validate_email(patient_email)

    booking = db.query_one(
        "SELECT b.status, s.slot_date, s.start_time, d.name AS dentist "
        "FROM bookings b "
        "JOIN patients p ON p.id = b.patient_id "
        "JOIN slots s ON s.id = b.slot_id "
        "JOIN dentists d ON d.id = s.dentist_id "
        "WHERE b.id = ? AND LOWER(p.email) = ?",
        (booking_id, email),
    )
    # Same message for "no such booking" and "wrong email", so the tool cannot be
    # used to find out which booking numbers exist.
    if booking is None:
        raise NotFoundError("No booking found with that booking_id and email.")
    if booking["status"] == "cancelled":
        raise ConflictError(f"Booking {booking_id} is already cancelled.")

    # `AND status = 'confirmed'` makes the update safe if two cancellations race.
    changed = db.execute(
        "UPDATE bookings SET status = 'cancelled', cancelled_at = ? "
        "WHERE id = ? AND status = 'confirmed'",
        (now.isoformat(timespec="seconds"), booking_id),
    )
    if changed == 0:
        raise ConflictError(f"Booking {booking_id} is already cancelled.")

    return {
        "booking_id": booking_id,
        "status": "cancelled",
        "date": booking["slot_date"],
        "time": booking["start_time"],
        "dentist": booking["dentist"],
    }
