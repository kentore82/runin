"""Container progress uses fixed event names, counts and codes only."""
from datetime import datetime, timezone


def emit(event, **fields):
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(timestamp, event, *(f"{k}={v}" for k, v in fields.items()), flush=True)
