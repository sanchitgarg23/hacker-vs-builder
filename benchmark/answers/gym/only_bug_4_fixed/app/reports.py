"""What the manager needs: members and monthly numbers."""
import re
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from . import clock, fees, memberships
from .accounts import User
from .db import Db, like
from .permissions import require_role

router = APIRouter(prefix="/api")

PAGE_SIZE = 50


def month_range(month: str) -> tuple[int, int]:
    """The first second of the month and of the next month."""
    match = re.fullmatch(r"(20\d\d)-(0[1-9]|1[0-2])", month, re.ASCII)
    if match is None:
        raise HTTPException(422, "Write the month like 2026-05")
    year, number = int(match[1]), int(match[2])
    first = datetime(year, number, 1, tzinfo=timezone.utc)
    after = datetime(year + number // 12, number % 12 + 1, 1, tzinfo=timezone.utc)
    return int(first.timestamp()), int(after.timestamp())


@router.get("/members")
def members(
    db: Db,
    user: User,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
):
    """Everybody who signed up, staff too: they can also buy memberships and owe fees."""
    require_role(user, "manager")
    with db.read() as con:
        rows = con.execute(
            "SELECT id, email, name FROM users "
            "WHERE (casefold(name) LIKE ? ESCAPE '!' OR casefold(email) LIKE ? ESCAPE '!') "
            "ORDER BY name, id LIMIT ? OFFSET ?",
            (like(q), like(q), PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
        result = []
        for row in rows:
            current = memberships.membership_at(con, row["id"], clock.now())
            result.append(
                {
                    **dict(row),
                    "plan": current["plan"] if current else None,
                    "unpaid_cents": fees.unpaid(con, row["id"]),
                }
            )
        return result


@router.get("/reports/{month}")
def monthly_report(month: str, db: Db, user: User):
    require_role(user, "manager")
    first, after = month_range(month)
    with db.read() as con:
        sold = con.execute(
            "SELECT COUNT(*) AS number, COALESCE(SUM(price_cents), 0) AS cents "
            "FROM memberships WHERE bought_at >= ? AND bought_at < ?",
            (first, after),
        ).fetchone()
        paid_fees = con.execute(
            "SELECT COALESCE(SUM(cents), 0) FROM fees WHERE paid_at >= ? AND paid_at < ?",
            (first, after),
        ).fetchone()[0]
        visits = con.execute(
            "SELECT COALESCE(SUM(bookings.status = 'attended'), 0) AS attended, "
            "COALESCE(SUM(bookings.status = 'missed'), 0) AS missed "
            "FROM bookings JOIN classes ON classes.id = class_id "
            "WHERE classes.starts_at >= ? AND classes.starts_at < ?",
            (first, after),
        ).fetchone()
        return {
            "month": month,
            "memberships_sold": sold["number"],
            "membership_income_cents": sold["cents"],
            "fee_income_cents": paid_fees,
            "attended": visits["attended"],
            "missed": visits["missed"],
        }
