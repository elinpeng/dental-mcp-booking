# Dental MCP Booking Tools

A Python MCP server that lets an AI assistant check, book and cancel appointments at a
fictional dental clinic. Appointment data is stored in **SQLite** or **PostgreSQL** using
plain SQL, and the project is covered by **10 automated pytest tests** that run against
both databases.

> **Simulated system.** This is an educational and portfolio project. It is **not
> intended for clinical use**. All clinic, dentist, patient and booking data is
> **fictional and synthetic**. No real patient information or medical records are used.
> The tools only accept fictional `@example.com` email addresses.

## Technologies

- Python 3.12, managed with [uv](https://docs.astral.sh/uv/)
- [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/) (official) for the MCP server
- SQLite (built into Python) and PostgreSQL ([psycopg 3](https://www.psycopg.org/psycopg3/))
- pytest for testing, with [pgserver](https://pypi.org/project/pgserver/) to run a real
  PostgreSQL server locally without Docker

## How it works

```
MCP client (MCP Inspector / Claude Desktop)
        │  stdio
        ▼
server.py   – the 3 MCP tools (thin wrappers)
        ▼
service.py  – validation and booking rules
slots.py    – generates appointment slots for a rolling 3-month window
        ▼
db.py       – one small database layer for both SQLite and PostgreSQL
        ▼
SQLite file  or  PostgreSQL server
```

**The clinic:** two fictional dentists, open Monday–Friday 08:00–17:00 with 30-minute
slots, lunch 12:00–12:30, closed at weekends. Slots are created automatically for the
next three months. This never changes existing bookings, and past slots cannot be booked.

**Database tables:** `dentists`, `patients`, `slots` and `bookings`. The same SQL runs on
both databases. Only the schema files differ slightly (`schema_sqlite.sql` and
`schema_postgres.sql`). Two rules are enforced by the database itself:

- `UNIQUE (dentist_id, slot_date, start_time)` on `slots`, so creating the same slot twice
  is impossible.
- A partial unique index on `bookings (slot_id) WHERE status = 'confirmed'`, so **a slot
  can never be double booked**, even if two requests arrive at the same moment. A
  cancelled slot can be booked again.

## MCP tools

| Tool | Input | Result |
|---|---|---|
| `check_available_appointments` | `year`, ISO `week`, optional `dentist` | All 7 days (Monday–Sunday), each with a status (`available`, `fully_booked`, `closed`, `past`) and its free slots |
| `book_appointment` | `slot_id`, `patient_name`, `patient_email` | Booking ID and booking details |
| `cancel_appointment` | `booking_id`, `patient_email` | Cancellation confirmation (only works if the email matches the booking) |

Example result of `check_available_appointments` (shortened):

```json
{"year": 2026, "week": 49, "days": [
  {"date": "2026-11-30", "weekday": "Monday", "status": "fully_booked", "slots": []},
  {"date": "2026-12-01", "weekday": "Tuesday", "status": "available",
   "slots": [{"slot_id": 104, "time": "08:30", "dentist": "Dr. Anna Lindqvist"}]},
  {"date": "2026-12-05", "weekday": "Saturday", "status": "closed", "slots": []}
]}
```

Invalid input (an unknown week, a taken slot, a non-`example.com` email, ...) returns a
clear error message to the MCP client.

## Setup

Requires macOS or Linux with [uv](https://docs.astral.sh/uv/getting-started/installation/)
installed. uv downloads the right Python version itself.

```bash
git clone <your-repo-url> dental-mcp-booking
cd dental-mcp-booking
uv sync                                       # create .venv and install dependencies
uv run python -m dental_booking.init_db --seed  # create the SQLite database with demo data
```

The SQLite database is created at `data/dental.db`. Delete it and run the command again to
reset the demo data.

## Running the server

**MCP Inspector** (a browser UI for trying MCP tools, needs [Node.js](https://nodejs.org/)):

```bash
uv run mcp dev src/dental_booking/server.py
```

Open the link it prints, go to **Tools**, and try `check_available_appointments` with a
week in the next three months, then book and cancel a slot.

**Claude Desktop:** add this to `claude_desktop_config.json` (Claude Desktop → Settings →
Developer → Edit Config). Use full paths, because Claude Desktop does not use your shell's
`PATH`. Run `which uv` to find the path to uv.

```json
{
  "mcpServers": {
    "dental-booking": {
      "command": "/full/path/to/uv",
      "args": [
        "--directory", "/full/path/to/dental-mcp-booking",
        "run", "python", "-m", "dental_booking.server"
      ]
    }
  }
}
```

Restart Claude Desktop, then ask for example: *"Which appointments are free in week 49 of
2026 with Dr. Erik Johansson?"*

## Using PostgreSQL

The app uses SQLite by default. To use PostgreSQL, set two environment variables:

```bash
export DB_BACKEND=postgres
export DATABASE_URL='postgresql://USER:PASSWORD@localhost:5432/DBNAME'
```

If you don't have PostgreSQL installed, the helper script starts a real local PostgreSQL
server (no Docker needed) and prints the `DATABASE_URL` to use:

```bash
uv run python scripts/local_postgres.py        # keep this terminal open; Ctrl+C stops it
```

Then, in a second terminal, export the two variables it prints and run:

```bash
uv run python -m dental_booking.init_db --seed
uv run mcp dev src/dental_booking/server.py
```

The helper keeps its data in `~/.dental-mcp-booking/pgdata`. Delete that folder to remove it.

## Tests

```bash
uv run pytest -v
```

The 10 test functions each run twice, once on SQLite and once on PostgreSQL, so the output
shows **20 passed**. Every test gets a fresh, empty database. For PostgreSQL, the tests
start a temporary server with pgserver automatically, or use `DATABASE_URL` if it is set.
Unset `DATABASE_URL` if it points to a server that is not running.

| # | Test | What it checks |
|---|---|---|
| 1 | `test_mcp_tools_work_end_to_end` | Through a real MCP client: the 3 tools are listed, and check → book → double-book → cancel works, with clear error results |
| 2 | `test_check_week_returns_seven_days_with_statuses` | A week returns Monday–Sunday with the right status for each day |
| 3 | `test_dentist_filter_and_no_lunch_slot` | The dentist filter works, and 12:00 is never offered |
| 4 | `test_booking_succeeds_and_slot_disappears` | A booking is stored and the slot is no longer available |
| 5 | `test_double_booking_is_prevented` | A taken slot cannot be booked again, by the app or by direct SQL |
| 6 | `test_cancel_frees_slot_and_allows_rebooking` | Cancelling frees the slot, and it can be booked again |
| 7 | `test_cancel_rejects_wrong_email_and_unknown_booking` | Only the matching email can cancel a booking |
| 8 | `test_input_validation_rejects_bad_values` | Invalid IDs, names, emails and dentists are rejected, and nothing is stored |
| 9 | `test_past_slots_and_out_of_window_weeks_are_rejected` | Past slots, non-existent weeks and weeks outside the 3-month window are rejected |
| 10 | `test_ensure_slots_is_idempotent_and_keeps_bookings` | Slots follow the clinic schedule, and regenerating them never changes existing bookings |

## Project structure

```
src/dental_booking/
  server.py         MCP server and the 3 tools
  service.py        booking rules and input validation
  slots.py          rolling slot generation
  db.py             database layer (SQLite + PostgreSQL)
  schema_*.sql      table definitions for each database
  seed.py           fictional demo data
  init_db.py        creates the database (and demo data with --seed)
  config.py         settings and clinic opening hours
scripts/local_postgres.py   local PostgreSQL server without Docker
tests/              the 10 pytest tests
```

## Design notes

- **Plain SQL, no ORM.** All queries use `?` placeholders, which `db.py` converts to `%s`
  for PostgreSQL. Values are always passed as parameters, never pasted into the SQL.
- **Dates and times are stored as text** (`2026-12-01`, `09:30`) so the same SQL works on
  both databases. A production system would use PostgreSQL's native date and time types.
- **Time is passed in, not read inside the logic.** The server uses the current time in
  `Europe/Stockholm`, and the tests use a fixed date so their results never change.
