"""Run a local PostgreSQL server for trying the project (no Docker needed).

Usage:
    uv run python scripts/local_postgres.py

Starts a real PostgreSQL server (bundled in the `pgserver` dev dependency) whose
data lives in ~/.dental-mcp-booking/pgdata, prints the DATABASE_URL to use, and
keeps running until you press Ctrl+C. Run the project in another terminal.

If you already have PostgreSQL installed, you do not need this script: set
DATABASE_URL to your own server instead.
"""

import sys
import time
from pathlib import Path

import pgserver

# Kept outside the project: project paths often contain spaces (which pgserver cannot
# handle) and can be long (unix socket paths are limited to about 100 characters).
DEFAULT_PGDATA = Path.home() / ".dental-mcp-booking" / "pgdata"
MAX_PATH_LENGTH = 85


def main() -> None:
    pgdata = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PGDATA
    if " " in str(pgdata) or len(str(pgdata)) > MAX_PATH_LENGTH:
        sys.exit(
            f"Unsuitable data folder: {pgdata}\nThe path must contain no spaces and be at "
            f"most {MAX_PATH_LENGTH} characters long. Pass a different folder, e.g.:\n"
            "  uv run python scripts/local_postgres.py /tmp/dental_pg"
        )
    pgdata.parent.mkdir(parents=True, exist_ok=True)

    server = pgserver.get_server(pgdata, cleanup_mode="stop")
    try:
        print("PostgreSQL is running. In another terminal, run:\n")
        print("  export DB_BACKEND=postgres")
        print(f"  export DATABASE_URL='{server.get_uri()}'\n")
        print("Press Ctrl+C here to stop the server (your data is kept).")
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nStopping PostgreSQL...")
    finally:
        server.cleanup()


if __name__ == "__main__":
    main()
