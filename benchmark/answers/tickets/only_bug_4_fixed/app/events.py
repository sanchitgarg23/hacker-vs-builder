"""Events: the organizer prepares them, everybody can find the published ones."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from . import clock, refunds, ticket_types
from .accounts import User
from .db import Db, like
from .fields import Email, Id, Moment, text

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organizer_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    venue TEXT NOT NULL,
    starts_at INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS door_staff (
    event_id INTEGER NOT NULL REFERENCES events(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (event_id, user_id)
);
-- Events that were cancelled as a draft. They were never public and stay private.
CREATE TABLE IF NOT EXISTS withdrawn_drafts (
    event_id INTEGER PRIMARY KEY REFERENCES events(id)
);
"""

PAGE_SIZE = 50

router = APIRouter(prefix="/api")


class NewEvent(BaseModel):
    title: text(1, 100)
    description: text(0, 2000) = ""
    venue: text(1, 150)
    starts_at: Moment


class EventChange(BaseModel):
    title: text(1, 100) | None = None
    description: text(0, 2000) | None = None
    venue: text(1, 150) | None = None


class NewStaff(BaseModel):
    email: Email


def find_event(con, event_id: int):
    row = con.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Event not found")
    return row


def find_my_event(con, event_id: int, user: dict):
    """An event for its organizer. For everybody else it does not exist here."""
    event = find_event(con, event_id)
    if event["organizer_id"] != user["id"]:
        raise HTTPException(404, "Event not found")
    return event


def was_published(con, event) -> bool:
    """Only an event that was published at some time may be seen by the public."""
    if event["status"] == "draft":
        return False
    row = con.execute(
        "SELECT 1 FROM withdrawn_drafts WHERE event_id = ?", (event["id"],)
    ).fetchone()
    return row is None


def works_at_door(con, event, user: dict) -> bool:
    """Door staff get access when the event is published. A draft is for its organizer only."""
    if event["organizer_id"] == user["id"]:
        return True
    if not was_published(con, event):
        return False
    row = con.execute(
        "SELECT 1 FROM door_staff WHERE event_id = ? AND user_id = ?", (event["id"], user["id"])
    ).fetchone()
    return row is not None


def event_json(con, event) -> dict:
    organizer = con.execute(
        "SELECT name FROM users WHERE id = ?", (event["organizer_id"],)
    ).fetchone()
    return {
        "id": event["id"],
        "title": event["title"],
        "description": event["description"],
        "venue": event["venue"],
        "starts_at": clock.iso(event["starts_at"]),
        "status": event["status"],
        "organizer": organizer["name"],
        "ticket_types": ticket_types.types_json(con, event["id"]),
    }


@router.get("/events")
def list_events(
    db: Db,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
):
    """Published events that have not started yet."""
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM events WHERE status = 'published' AND starts_at > ? "
            "AND (casefold(title) LIKE ? ESCAPE '!' OR casefold(venue) LIKE ? ESCAPE '!') "
            "ORDER BY starts_at, id LIMIT ? OFFSET ?",
            (clock.now(), like(q), like(q), PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
        return [event_json(con, row) for row in rows]


@router.get("/events/{event_id}")
def one_event(event_id: Id, db: Db):
    with db.read() as con:
        event = find_event(con, event_id)
        if not was_published(con, event):
            raise HTTPException(404, "Event not found")
        return event_json(con, event)


@router.get("/my/events")
def my_events(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM events WHERE organizer_id = ? ORDER BY starts_at, id", (user["id"],)
        ).fetchall()
        return [event_json(con, row) for row in rows]


@router.post("/events", status_code=201)
def add_event(body: NewEvent, db: Db, user: User):
    if body.starts_at <= clock.now():
        raise HTTPException(422, "An event must start in the future")
    with db.write() as con:
        event_id = con.execute(
            "INSERT INTO events (organizer_id, title, description, venue, starts_at, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user["id"], body.title, body.description, body.venue, body.starts_at, clock.now()),
        ).lastrowid
        return event_json(con, find_event(con, event_id))


@router.patch("/events/{event_id}")
def change_event(event_id: Id, body: EventChange, db: Db, user: User):
    with db.write() as con:
        old = find_my_event(con, event_id, user)
        if old["status"] == "cancelled":
            raise HTTPException(409, "This event is cancelled")
        new = {**dict(old), **body.model_dump(exclude_none=True)}
        con.execute(
            "UPDATE events SET title = ?, description = ?, venue = ? WHERE id = ?",
            (new["title"], new["description"], new["venue"], event_id),
        )
        return event_json(con, find_event(con, event_id))


@router.post("/events/{event_id}/publish")
def publish(event_id: Id, db: Db, user: User):
    with db.write() as con:
        event = find_my_event(con, event_id, user)
        if event["status"] != "draft":
            raise HTTPException(409, "Only a draft can be published")
        if event["starts_at"] <= clock.now():
            raise HTTPException(409, "This event is in the past")
        if not ticket_types.types_json(con, event_id):
            raise HTTPException(409, "Add a ticket type first")
        con.execute("UPDATE events SET status = 'published' WHERE id = ?", (event_id,))
        return event_json(con, find_event(con, event_id))


@router.post("/events/{event_id}/cancel")
def cancel(event_id: Id, db: Db, user: User):
    """Cancel an event before it starts. Every ticket is paid back in full."""
    with db.write() as con:
        event = find_my_event(con, event_id, user)
        if event["status"] == "cancelled" or event["starts_at"] <= clock.now():
            raise HTTPException(409, "This event can no longer be cancelled")
        if event["status"] == "draft":
            con.execute("INSERT INTO withdrawn_drafts VALUES (?)", (event_id,))
        con.execute("UPDATE events SET status = 'cancelled' WHERE id = ?", (event_id,))
        refunds.refund_whole_event(con, event_id)
        return event_json(con, find_event(con, event_id))


@router.get("/events/{event_id}/staff")
def list_staff(event_id: Id, db: Db, user: User):
    with db.read() as con:
        find_my_event(con, event_id, user)
        rows = con.execute(
            "SELECT users.id, users.name, users.email FROM door_staff "
            "JOIN users ON users.id = user_id WHERE event_id = ? ORDER BY users.name, users.id",
            (event_id,),
        ).fetchall()
        return [dict(row) for row in rows]


@router.post("/events/{event_id}/staff", status_code=201)
def add_staff(event_id: Id, body: NewStaff, db: Db, user: User):
    with db.write() as con:
        find_my_event(con, event_id, user)
        person = con.execute(
            "SELECT id, name, email FROM users WHERE email = ?", (body.email,)
        ).fetchone()
        if person is None:
            raise HTTPException(404, "Nobody has an account with this email")
        con.execute("INSERT OR IGNORE INTO door_staff VALUES (?, ?)", (event_id, person["id"]))
        return dict(person)


@router.delete("/events/{event_id}/staff/{user_id}", status_code=204)
def remove_staff(event_id: Id, user_id: Id, db: Db, user: User):
    with db.write() as con:
        find_my_event(con, event_id, user)
        con.execute(
            "DELETE FROM door_staff WHERE event_id = ? AND user_id = ?", (event_id, user_id)
        )
