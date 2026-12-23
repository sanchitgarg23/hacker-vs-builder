"""The timetable: classes, their places and who takes part."""
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from . import clock, fees, profiles, waitlist
from .accounts import User
from .db import Db
from .fields import BodyId, Id, Moment, text, whole
from .permissions import require_class_staff, require_role

MAX_AHEAD = 365 * clock.DAY
LONGEST = 180

SCHEMA = """
CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trainer_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    room TEXT NOT NULL,
    starts_at INTEGER NOT NULL,
    ends_at INTEGER NOT NULL,
    capacity INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
);
CREATE INDEX IF NOT EXISTS classes_by_start ON classes (starts_at);
"""

router = APIRouter(prefix="/api")

Room = Literal["studio", "spin", "pool"]


class NewClass(BaseModel):
    title: text(1, 80)
    description: text(0, 500) = ""
    room: Room
    starts_at: Moment
    minutes: whole(15, LONGEST)
    capacity: whole(1, 100)


class ClassChange(BaseModel):
    title: text(1, 80) | None = None
    description: text(0, 500) | None = None
    capacity: whole(1, 100) | None = None


class Attendance(BaseModel):
    booking_id: BodyId
    attended: bool


def find_class(con, class_id: int):
    row = con.execute("SELECT * FROM classes WHERE id = ?", (class_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Class not found")
    return row


def booked_class_between(con, user_id: int, starts_at: int, ends_at: int):
    """A class in this period that the person has a place in or waits for.

    Nobody moves up once a class has started, so waiting for it no longer counts.
    """
    return con.execute(
        "SELECT class_id FROM bookings JOIN classes ON classes.id = class_id "
        "WHERE bookings.user_id = ? "
        "AND (bookings.status IN ('booked', 'attended', 'missed') "
        "OR (bookings.status = 'waiting' AND classes.starts_at > ?)) "
        "AND classes.starts_at < ? AND classes.ends_at > ?",
        (user_id, clock.now(), ends_at, starts_at),
    ).fetchone()


def class_json(con, gym_class) -> dict:
    counts = con.execute(
        "SELECT COALESCE(SUM(status IN ('booked', 'attended', 'missed')), 0) AS taken, "
        "COALESCE(SUM(status = 'waiting'), 0) AS waiting "
        "FROM bookings WHERE class_id = ?",
        (gym_class["id"],),
    ).fetchone()
    trainer = profiles.load(con, gym_class["trainer_id"])
    return {
        "id": gym_class["id"],
        "title": gym_class["title"],
        "description": gym_class["description"],
        "room": gym_class["room"],
        "starts_at": clock.iso(gym_class["starts_at"]),
        "ends_at": clock.iso(gym_class["ends_at"]),
        "capacity": gym_class["capacity"],
        "free_places": max(0, gym_class["capacity"] - counts["taken"]),
        "waiting": counts["waiting"],
        "status": gym_class["status"],
        "trainer": profiles.public_card(trainer),
    }


@router.get("/classes")
def timetable(db: Db, day: date | None = None, room: Room | None = None):
    """Coming classes, or all classes of one day (UTC)."""
    where, values = ["status = 'open'"], []
    if day is None:
        where.append("starts_at > ?")
        values.append(clock.now())
    else:
        first = int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())
        where.append("starts_at >= ? AND starts_at < ?")
        values += [first, first + clock.DAY]
    if room is not None:
        where.append("room = ?")
        values.append(room)
    with db.read() as con:
        rows = con.execute(
            f"SELECT * FROM classes WHERE {' AND '.join(where)} ORDER BY starts_at, id", values
        ).fetchall()
        return [class_json(con, row) for row in rows]


@router.get("/classes/{class_id}")
def one_class(class_id: Id, db: Db):
    with db.read() as con:
        return class_json(con, find_class(con, class_id))


@router.post("/classes", status_code=201)
def add_class(body: NewClass, db: Db, user: User):
    require_role(user, "trainer")
    now = clock.now()
    if not now < body.starts_at <= now + MAX_AHEAD:
        raise HTTPException(422, "A class must start in the coming year")
    ends_at = body.starts_at + body.minutes * 60
    with db.write() as con:
        clash = con.execute(
            "SELECT room FROM classes WHERE status = 'open' AND starts_at < ? AND ends_at > ? "
            "AND (room = ? OR trainer_id = ?)",
            (ends_at, body.starts_at, body.room, user["id"]),
        ).fetchone()
        if clash is not None:
            raise HTTPException(409, "The room or the trainer is busy at that time")
        if booked_class_between(con, user["id"], body.starts_at, ends_at) is not None:
            raise HTTPException(409, "You booked another class at that time")
        class_id = con.execute(
            "INSERT INTO classes (trainer_id, title, description, room, starts_at, ends_at, "
            "capacity) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user["id"],
                body.title,
                body.description,
                body.room,
                body.starts_at,
                ends_at,
                body.capacity,
            ),
        ).lastrowid
        return class_json(con, find_class(con, class_id))


@router.patch("/classes/{class_id}")
def change_class(class_id: Id, body: ClassChange, db: Db, user: User):
    with db.write() as con:
        gym_class = find_class(con, class_id)
        require_class_staff(user, gym_class)
        if gym_class["status"] != "open" or gym_class["starts_at"] <= clock.now():
            raise HTTPException(409, "This class can no longer be changed")
        capacity = body.capacity or gym_class["capacity"]
        if capacity < waitlist.places_taken(con, class_id):
            raise HTTPException(409, "More people than that already have a place")
        con.execute(
            "UPDATE classes SET title = ?, description = ?, capacity = ? WHERE id = ?",
            (
                body.title or gym_class["title"],
                gym_class["description"] if body.description is None else body.description,
                capacity,
                class_id,
            ),
        )
        for _ in range(capacity - gym_class["capacity"]):
            waitlist.promote_next(con, class_id)
        return class_json(con, find_class(con, class_id))


@router.delete("/classes/{class_id}", status_code=204)
def cancel_class(class_id: Id, db: Db, user: User):
    """The gym cancels a class. Nobody pays a fee for that."""
    with db.write() as con:
        gym_class = find_class(con, class_id)
        require_class_staff(user, gym_class)
        if gym_class["status"] != "open" or gym_class["starts_at"] <= clock.now():
            raise HTTPException(409, "This class can no longer be cancelled")
        con.execute("UPDATE classes SET status = 'cancelled' WHERE id = ?", (class_id,))
        con.execute(
            "UPDATE bookings SET status = 'cancelled', changed_at = ? "
            "WHERE class_id = ? AND status IN ('booked', 'waiting')",
            (clock.now(), class_id),
        )
        fees.drop_unpaid(con, class_id)
    return Response(status_code=204)


@router.get("/classes/{class_id}/roster")
def roster(class_id: Id, db: Db, user: User):
    """Who takes part, with the details a trainer needs to train them safely."""
    with db.read() as con:
        gym_class = find_class(con, class_id)
        require_class_staff(user, gym_class)
        rows = con.execute(
            "SELECT id, user_id, status FROM bookings WHERE class_id = ? "
            "AND status IN ('booked', 'waiting', 'attended', 'missed') ORDER BY id",
            (class_id,),
        ).fetchall()
        return [
            {
                "booking_id": row["id"],
                "status": row["status"],
                "member": profiles.contact_card(profiles.load(con, row["user_id"])),
            }
            for row in rows
        ]


@router.post("/classes/{class_id}/attendance")
def record_attendance(class_id: Id, body: Attendance, db: Db, user: User):
    with db.write() as con:
        gym_class = find_class(con, class_id)
        require_class_staff(user, gym_class)
        if gym_class["status"] != "open" or gym_class["starts_at"] > clock.now():
            raise HTTPException(409, "You can record this when the class has started")
        status = "attended" if body.attended else "missed"
        changed = con.execute(
            "UPDATE bookings SET status = ?, changed_at = ? WHERE id = ? AND class_id = ? "
            "AND status IN ('booked', 'attended', 'missed')",
            (status, clock.now(), body.booking_id, class_id),
        ).rowcount
        if changed == 0:
            raise HTTPException(404, "This person has no place in the class")
        return {"booking_id": body.booking_id, "status": status}
