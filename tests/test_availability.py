"""Tests for the weekly availability check (service layer)."""

from datetime import timedelta

from dental_booking.service import check_week

ANNA = "Dr. Anna Lindqvist"
ERIK = "Dr. Erik Johansson"
WEEK_33 = (2026, 33)  # Monday 10 - Sunday 16 August 2026


def test_check_week_returns_seven_days_with_statuses(seeded, now):
    """All 7 days come back, Monday to Sunday, each with the right status."""
    wednesday = now + timedelta(days=2)  # Mon/Tue are over, Wednesday is "today"
    result = check_week(seeded, *WEEK_33, None, wednesday)

    assert (result["year"], result["week"]) == WEEK_33
    days = result["days"]
    assert [d["date"] for d in days] == [f"2026-08-{n}" for n in range(10, 17)]
    assert [d["weekday"] for d in days] == [
        "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
    ]
    assert [d["status"] for d in days] == [
        "past", "past",      # before today
        "fully_booked",      # Wednesday: slots exist, all taken (demo data)
        "available", "available",
        "closed", "closed",  # weekend
    ]

    # Days without free slots are still present, with an empty slot list.
    assert all(d["slots"] == [] for d in days if d["status"] != "available")

    # Thursday is half booked: 8 of 17 times are free, for both dentists.
    thursday = days[3]
    assert len(thursday["slots"]) == 16
    assert set(thursday["slots"][0]) == {"slot_id", "time", "dentist"}


def test_dentist_filter_and_no_lunch_slot(seeded, now):
    """The dentist filter narrows slots and statuses; 12:00 is never offered."""
    friday = 4  # index of Friday in the week; Dr. Anna is fully booked that day

    everyone = check_week(seeded, *WEEK_33, None, now)["days"][friday]
    anna = check_week(seeded, *WEEK_33, ANNA, now)["days"][friday]
    erik = check_week(seeded, *WEEK_33, "dr. erik johansson", now)["days"][friday]  # any case

    assert anna["status"] == "fully_booked" and anna["slots"] == []
    assert erik["status"] == "available"
    assert len(erik["slots"]) == 17
    assert {s["dentist"] for s in erik["slots"]} == {ERIK}
    assert everyone["slots"] == erik["slots"]  # Anna has nothing free on Friday

    for day in check_week(seeded, *WEEK_33, None, now)["days"]:
        assert "12:00" not in [s["time"] for s in day["slots"]]
