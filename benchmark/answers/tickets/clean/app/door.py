"""Checking tickets at the door."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import clock, events, ticket_types, tickets
from .accounts import User
from .db import Db
from .fields import Id, text

DOORS_OPEN = 3 * clock.HOUR
DOORS_CLOSE = 12 * clock.HOUR

router = APIRouter(prefix="/api/events/{event_id}")


class Scan(BaseModel):
    code: text(1, 100)


def find_door_event(con, event_id: int, user: dict):
    event = events.find_event(con, event_id)
    if not events.works_at_door(con, event, user):
        raise HTTPException(403, "You do not work at this door")
    return event


@router.post("/check-in")
def check_in(event_id: Id, body: Scan, db: Db, user: User):
    now = clock.now()
    with db.write() as con:
        event = find_door_event(con, event_id, user)
        if event["status"] != "published":
            raise HTTPException(409, "This event is not open")
        if not event["starts_at"] - DOORS_OPEN <= now <= event["starts_at"] + DOORS_CLOSE:
            raise HTTPException(409, "The doors are closed now")
        ticket = tickets.find_by_code(con, body.code)
        if ticket is None or ticket["event_id"] != event_id:
            raise HTTPException(404, "This is not a ticket for this event")
        if ticket["status"] == "used":
            raise HTTPException(409, "This ticket was already used")
        if ticket["status"] != "valid":
            raise HTTPException(409, "This ticket is not valid")
        con.execute(
            "UPDATE tickets SET status = 'used', used_at = ? WHERE id = ?", (now, ticket["id"])
        )
        holder = con.execute(
            "SELECT name FROM users WHERE id = ?", (ticket["holder_id"],)
        ).fetchone()
        kind = ticket_types.find_type(con, ticket["ticket_type_id"])
        return {"ticket_id": ticket["id"], "holder": holder["name"], "type": kind["name"]}


@router.get("/door")
def door_status(event_id: Id, db: Db, user: User):
    """How many people are inside and how many are still expected."""
    with db.read() as con:
        event = find_door_event(con, event_id, user)
        counts = con.execute(
            "SELECT COALESCE(SUM(used_at IS NOT NULL), 0) AS inside, "
            "COALESCE(SUM(status IN ('valid', 'transferring')), 0) AS expected "
            "FROM tickets WHERE event_id = ?",
            (event_id,),
        ).fetchone()
        return {"title": event["title"], **dict(counts)}
