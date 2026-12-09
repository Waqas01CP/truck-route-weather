"""The current time, in one place so tests can fix it."""
from datetime import datetime, timezone


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
