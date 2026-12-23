"""Fees for cancelling too late."""
from fastapi import APIRouter, HTTPException

from . import clock
from .accounts import User
from .db import Db
from .fields import Id
from .permissions import require_role

LATE_FEE = 500
MOST_UNPAID = 1000

SCHEMA = """
CREATE TABLE IF NOT EXISTS fees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    cents INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    paid_at INTEGER
);
"""

router = APIRouter(prefix="/api")


def charge(con, user_id: int, booking_id: int) -> int:
    con.execute(
        "INSERT INTO fees (user_id, booking_id, cents, created_at) VALUES (?, ?, ?, ?)",
        (user_id, booking_id, LATE_FEE, clock.now()),
    )
    return LATE_FEE


def drop_unpaid(con, class_id: int) -> None:
    """The gym cancelled this class, so nobody owes a fee for it any more."""
    con.execute(
        "DELETE FROM fees WHERE paid_at IS NULL "
        "AND booking_id IN (SELECT id FROM bookings WHERE class_id = ?)",
        (class_id,),
    )


def unpaid(con, user_id: int) -> int:
    return con.execute(
        "SELECT COALESCE(SUM(cents), 0) FROM fees WHERE user_id = ? AND paid_at IS NULL",
        (user_id,),
    ).fetchone()[0]


def check_unpaid(con, user_id: int) -> None:
    if unpaid(con, user_id) >= MOST_UNPAID:
        raise HTTPException(409, "Please pay your fees before you book again")


@router.get("/fees")
def my_fees(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT id, booking_id, cents, created_at, paid_at FROM fees "
            "WHERE user_id = ? ORDER BY id",
            (user["id"],),
        ).fetchall()
        return {
            "unpaid_cents": unpaid(con, user["id"]),
            "fees": [
                {
                    **dict(row),
                    "created_at": clock.iso(row["created_at"]),
                    "paid_at": clock.iso(row["paid_at"]),
                }
                for row in rows
            ],
        }


@router.post("/members/{member_id}/fees/pay")
def record_payment(member_id: Id, db: Db, user: User):
    """The front desk took the money, so the member's fees are paid."""
    require_role(user, "manager")
    with db.write() as con:
        if con.execute("SELECT 1 FROM users WHERE id = ?", (member_id,)).fetchone() is None:
            raise HTTPException(404, "Member not found")
        paid = unpaid(con, member_id)
        con.execute(
            "UPDATE fees SET paid_at = ? WHERE user_id = ? AND paid_at IS NULL",
            (clock.now(), member_id),
        )
        return {"paid_cents": paid}
