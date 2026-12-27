"""Manual, single-activity archive. Credentials arrive via stdin only."""
import argparse
import fcntl
import os
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

from runin.config import settings
from runin.archive import sync
from runin.garmin import Garmin
from runin.storage import initialize


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("--activity-id", type=int)
    parser.add_argument("--metrics-until", type=date.fromisoformat,
                        help="Archive current HR zones and weight from DAY through this date")
    args = parser.parse_args()
    if args.metrics_until and (args.activity_id or args.metrics_until < args.day):
        parser.error("Metric ranges need an end on or after DAY and no activity ID.")
    if args.day < settings.start:
        parser.error("Date precedes the agreed start of history.")
    key = next((line.partition("=")[2].strip().strip("'\"") for line in sys.stdin
                if line.startswith("GARMIN_API_KEY=")), "")
    if not key:
        parser.error("Provide GARMIN_API_KEY via stdin.")
    os.umask(0o077)
    root = Path(os.getenv("RUNIN_DATA_DIR", "data"))
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".sync.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another import is active.")
        initialize(root)
        with closing(sqlite3.connect(root / "raw.sqlite")) as db:
            run_id, status, counts = sync(db, Garmin(key), args.day.isoformat(), args.activity_id,
                                          metrics_until=args.metrics_until)
            print("Sync", run_id, status, counts)
            for kind, code in db.execute(
                "SELECT object_type,error_code FROM sync_items WHERE run_id=? AND status='failed'", (run_id,)
            ):
                print(kind, code)
            return int(status != "completed")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        # Never emit request, response or exception details from the live import.
        sys.exit("Import stopped: " + type(error).__name__)
