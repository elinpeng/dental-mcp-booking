"""Create the database tables, and optionally fill them with demo data.

Usage:
    uv run python -m dental_booking.init_db           # tables only
    uv run python -m dental_booking.init_db --seed    # tables + fictional demo data
"""

import argparse

from dental_booking.config import clinic_now, get_settings
from dental_booking.db import connect, init_schema
from dental_booking.seed import seed


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the database schema.")
    parser.add_argument("--seed", action="store_true", help="add fictional demo data")
    args = parser.parse_args()

    settings = get_settings()
    db = connect(settings)
    try:
        init_schema(db)
        if args.seed:
            seed(db, clinic_now(settings))
    finally:
        db.close()
    target = settings.sqlite_path if settings.db_backend == "sqlite" else settings.database_url
    print(f"Schema ready ({settings.db_backend}): {target}")
    if args.seed:
        print("Demo data added (dentists, patients, slots, bookings).")


if __name__ == "__main__":
    main()
