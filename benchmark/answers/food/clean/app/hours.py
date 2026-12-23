"""Opening hours. Times are written like 18:30 and are in UTC."""
from datetime import datetime, timezone
from typing import Annotated

from pydantic import StringConstraints

from . import clock

TimeOfDay = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


def time_of_day() -> str:
    return datetime.fromtimestamp(clock.now(), timezone.utc).strftime("%H:%M")


def is_open(opens: str, closes: str) -> bool:
    now = time_of_day()
    if opens == closes:  # open all day
        return True
    if opens < closes:
        return opens <= now < closes
    return now >= opens or now < closes
