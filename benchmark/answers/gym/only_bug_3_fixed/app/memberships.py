"""Memberships: buying, renewing and what a membership allows."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import clock
from .accounts import User
from .db import Db

LENGTH = 30 * clock.DAY
MAX_AHEAD = 90 * clock.DAY
PLANS = {
    "basic": {"price_cents": 3900, "max_upcoming": 3},
    "plus": {"price_cents": 6900, "max_upcoming": 10},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS memberships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    plan TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    starts_at INTEGER NOT NULL,
    ends_at INTEGER NOT NULL,
    bought_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS memberships_by_user ON memberships (user_id, ends_at);
"""

router = APIRouter(prefix="/api")


class Purchase(BaseModel):
    plan: Literal["basic", "plus"]


def membership_at(con, user_id: int, moment: int):
    """The membership that covers this moment, if there is one."""
    return con.execute(
        "SELECT * FROM memberships WHERE user_id = ? AND starts_at <= ? AND ends_at > ?",
        (user_id, moment, moment),
    ).fetchone()


def last_membership(con, user_id: int):
    return con.execute(
        "SELECT * FROM memberships WHERE user_id = ? AND ends_at > ? "
        "ORDER BY ends_at DESC LIMIT 1",
        (user_id, clock.now()),
    ).fetchone()


def upcoming_places(con, user_id: int) -> int:
    """How many coming classes this member holds a place for."""
    return con.execute(
        "SELECT COUNT(*) FROM bookings JOIN classes ON classes.id = class_id "
        "WHERE bookings.user_id = ? AND bookings.status IN ('booked', 'waiting') "
        "AND classes.starts_at > ?",
        (user_id, clock.now()),
    ).fetchone()[0]


def check_allowance(con, user_id: int, class_start: int) -> None:
    """Stop the booking if the membership does not allow it."""
    membership = membership_at(con, user_id, class_start)
    if membership is None:
        raise HTTPException(403, "You need a membership that covers the day of this class")
    limit = PLANS[membership["plan"]]["max_upcoming"]
    if upcoming_places(con, user_id) >= limit:
        raise HTTPException(409, f"Your membership allows {limit} upcoming classes")


def membership_json(row) -> dict:
    return {
        "id": row["id"],
        "plan": row["plan"],
        "price_cents": row["price_cents"],
        "starts_at": clock.iso(row["starts_at"]),
        "ends_at": clock.iso(row["ends_at"]),
    }


@router.get("/plans")
def plans():
    return [{"plan": name, "days": 30, **plan} for name, plan in PLANS.items()]


@router.get("/memberships")
def my_memberships(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM memberships WHERE user_id = ? ORDER BY starts_at", (user["id"],)
        ).fetchall()
        return [membership_json(row) for row in rows]


@router.post("/memberships", status_code=201)
def buy_membership(body: Purchase, db: Db, user: User):
    now = clock.now()
    with db.write() as con:
        last = last_membership(con, user["id"])
        if last is not None and last["plan"] != body.plan:
            raise HTTPException(409, "You can change plans when your membership has ended")
        starts_at = last["ends_at"] if last is not None else now
        ends_at = starts_at + LENGTH
        if ends_at > now + MAX_AHEAD:
            raise HTTPException(409, "You can renew for at most 90 days ahead")
        membership_id = con.execute(
            "INSERT INTO memberships (user_id, plan, price_cents, starts_at, ends_at, "
            "bought_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user["id"], body.plan, PLANS[body.plan]["price_cents"], starts_at, ends_at, now),
        ).lastrowid
        row = con.execute("SELECT * FROM memberships WHERE id = ?", (membership_id,)).fetchone()
        return membership_json(row)
