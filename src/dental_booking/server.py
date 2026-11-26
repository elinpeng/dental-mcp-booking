"""MCP server for the Dental MCP Booking Tools project.

Exposes three tools to an MCP client (MCP Inspector, Claude Desktop, ...):
  - check_available_appointments
  - book_appointment
  - cancel_appointment

The tools are thin wrappers: they open a database connection, make sure the
rolling slots exist, call the matching function in service.py, and close the
connection again. Expected problems (bad input, slot already booked, ...) are
reported to the client as MCP error results that carry a clear message.

SIMULATED SYSTEM: all clinic and patient data is fictional (example.com emails
only). It is for education and portfolio purposes, not for clinical use.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from dental_booking import service
from dental_booking.config import Settings, clinic_now, get_settings
from dental_booking.db import Database, connect, init_schema
from dental_booking.seed import seed_reference_data
from dental_booking.service import BookingError
from dental_booking.slots import ensure_slots


def create_server(
    settings: Settings | None = None,
    clock: Callable[[], datetime] | None = None,
) -> MCPServer:
    """Build the MCP server.

    `settings` picks the database (default: from environment variables) and
    `clock` returns the current time (default: real clinic time). Tests pass a
    fixed clock so results do not depend on the date they are run.
    """
    settings = settings or get_settings()
    clock = clock or (lambda: clinic_now(settings))
    server = MCPServer("Dental Booking")

    @contextmanager
    def session() -> Iterator[tuple[Database, datetime]]:
        """A ready-to-use database connection plus the current time."""
        db = connect(settings)
        try:
            init_schema(db)  # creates tables on a brand-new database
            if not db.query_one("SELECT id FROM dentists LIMIT 1"):
                seed_reference_data(db)  # the clinic needs its (fictional) dentists
            now = clock()
            ensure_slots(db, now)  # keep the rolling 3-month window filled
            yield db, now
        except BookingError as exc:
            # An expected problem (bad input, slot taken, ...). ToolError makes the SDK
            # send this message to the client instead of a generic "tool crashed" text.
            raise ToolError(str(exc)) from None
        finally:
            db.close()

    @server.tool()
    def check_available_appointments(
        year: int, week: int, dentist: str | None = None
    ) -> dict[str, Any]:
        """List free appointment slots for one ISO week, grouped by day (Monday-Sunday).

        Every day is returned with a status: "available", "fully_booked",
        "closed" (weekend) or "past". Free slots include the slot_id needed to
        book. Optionally filter by dentist name.
        """
        with session() as (db, now):
            return service.check_week(db, year, week, dentist, now)

    @server.tool()
    def book_appointment(
        slot_id: int, patient_name: str, patient_email: str
    ) -> dict[str, Any]:
        """Book a free slot (use a slot_id from check_available_appointments).

        This is a simulation: use a fictional patient name and an email ending
        in @example.com. Real patient information is rejected.
        """
        with session() as (db, now):
            return service.book_appointment(db, slot_id, patient_name, patient_email, now)

    @server.tool()
    def cancel_appointment(booking_id: int, patient_email: str) -> dict[str, Any]:
        """Cancel a booking. The email must match the one used when booking."""
        with session() as (db, now):
            return service.cancel_appointment(db, booking_id, patient_email, now)

    return server


# MCP Inspector (`mcp dev`) and `mcp run` look for a module-level server object.
mcp = create_server()


def main() -> None:
    """Run the server over stdio (the transport used by MCP clients)."""
    mcp.run()


if __name__ == "__main__":
    main()
