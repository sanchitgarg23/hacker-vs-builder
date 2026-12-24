"""Field types shared by the request bodies."""
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Path, Query
from pydantic import AfterValidator, AwareDatetime, EmailStr, Field, StringConstraints

MAX_ID = 2**53
MAX_CENTS = 100_000_000
EARLIEST = datetime(2000, 1, 1, tzinfo=timezone.utc)
LATEST = datetime(2100, 1, 1, tzinfo=timezone.utc)


def text(low: int, high: int):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=low, max_length=high)
    ]


def whole(low: int, high: int):
    return Annotated[int, Field(strict=True, ge=low, le=high)]


def _to_seconds(value: datetime) -> int:
    if not EARLIEST <= value < LATEST:
        raise ValueError("choose a date between 2000 and 2100")
    return int(value.timestamp())


# A date and time with a time zone, kept as seconds since 1970.
Moment = Annotated[AwareDatetime, AfterValidator(_to_seconds)]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
Id = Annotated[int, Path(ge=1, le=MAX_ID)]
BodyId = whole(1, MAX_ID)
Cents = whole(0, MAX_CENTS)
Price = whole(1, MAX_CENTS)
Quantity = whole(1, 1000)
Country = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{2}$")
]
Page = Annotated[int, Query(ge=1, le=100_000)]
Search = Annotated[str, Query(max_length=100)]
