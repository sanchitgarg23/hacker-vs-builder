"""Members book places in classes and cancel them."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import clock, fees, memberships, waitlist
from .accounts import User
from .classes import booked_class_between, find_class
from .db import Db
from .fields import BodyId, Id

FREE_CANCELLATION = 12 * clock.HOUR

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id INTEGER NOT NULL REFERENCES classes(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    changed_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking ON bookings (class_id, user_id)
    WHERE status IN ('booked', 'waiting', 'attended', 'missed');
"""

router = APIRouter(prefix="/api")


class NewBooking(BaseModel):
    class_id: BodyId


def booking_json(con, booking) -> dict:
    gym_class = find_class(con, booking["class_id"])
    return {
        "id": booking["id"],
        "status": booking["status"],
        "waiting_position": waitlist.position(con, booking),
        "class": {
            "id": gym_class["id"],
            "title": gym_class["title"],
            "room": gym_class["room"],
            "starts_at": clock.iso(gym_class["starts_at"]),
            "ends_at": clock.iso(gym_class["ends_at"]),
        },
    }


def find_booking(con, booking_id: int, user: dict):
    row = con.execute(
        "SELECT * FROM bookings WHERE id = ? AND user_id = ?", (booking_id, user["id"])
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Booking not found")
    return row


def check_calendar(con, user_id: int, gym_class) -> None:
    """Nobody can be in two classes at the same time, as a guest or as the trainer."""
    clash = booked_class_between(con, user_id, gym_class["starts_at"], gym_class["ends_at"])
    if clash is not None:
        if clash["class_id"] == gym_class["id"]:
            raise HTTPException(409, "You already booked this class")
        raise HTTPException(409, "You have another class at that time")
    teaches = con.execute(
        "SELECT 1 FROM classes WHERE trainer_id = ? AND status = 'open' "
        "AND starts_at < ? AND ends_at > ?",
        (user_id, gym_class["ends_at"], gym_class["starts_at"]),
    ).fetchone()
    if teaches is not None:
        raise HTTPException(409, "You teach a class at that time")


@router.get("/bookings")
def my_bookings(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT bookings.* FROM bookings JOIN classes ON classes.id = class_id "
            "WHERE user_id = ? ORDER BY classes.starts_at, bookings.id",
            (user["id"],),
        ).fetchall()
        return [booking_json(con, row) for row in rows]


@router.post("/bookings", status_code=201)
def book(body: NewBooking, db: Db, user: User):
    now = clock.now()
    with db.write() as con:
        gym_class = find_class(con, body.class_id)
        if gym_class["status"] != "open" or gym_class["starts_at"] <= now:
            raise HTTPException(409, "This class can no longer be booked")
        if gym_class["trainer_id"] == user["id"]:
            raise HTTPException(409, "You are the trainer of this class")
        check_calendar(con, user["id"], gym_class)
        memberships.check_allowance(con, user["id"], gym_class["starts_at"])
        fees.check_unpaid(con, user["id"])
        full = waitlist.places_taken(con, gym_class["id"]) >= gym_class["capacity"]
        status = "waiting" if full or waitlist.someone_waits(con, gym_class["id"]) else "booked"
        booking_id = con.execute(
            "INSERT INTO bookings (class_id, user_id, status, created_at, changed_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (gym_class["id"], user["id"], status, now, now),
        ).lastrowid
        return booking_json(con, find_booking(con, booking_id, user))


@router.delete("/bookings/{booking_id}")
def cancel(booking_id: Id, db: Db, user: User):
    now = clock.now()
    with db.write() as con:
        booking = find_booking(con, booking_id, user)
        gym_class = find_class(con, booking["class_id"])
        if booking["status"] not in ("booked", "waiting") or gym_class["starts_at"] <= now:
            raise HTTPException(409, "This booking can no longer be cancelled")
        con.execute(
            "UPDATE bookings SET status = 'cancelled', changed_at = ? WHERE id = ?",
            (now, booking_id),
        )
        fee = 0
        if booking["status"] == "booked":
            if gym_class["starts_at"] - now < FREE_CANCELLATION:
                fee = fees.charge(con, user["id"], booking_id)
            waitlist.promote_next(con, gym_class["id"])
        return {**booking_json(con, find_booking(con, booking_id, user)), "fee_cents": fee}
