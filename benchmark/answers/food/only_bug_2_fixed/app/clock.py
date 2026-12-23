"""One place for the time, in whole seconds since 1970 (UTC)."""
import time
from datetime import datetime, timezone

HOUR = 3600
DAY = 24 * HOUR


def now() -> int:
    return int(time.time())


def iso(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
