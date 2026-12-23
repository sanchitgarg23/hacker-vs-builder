"""The kinds of tickets of an event, with their price and number."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import clock, events
from .accounts import User
from .db import Db
from .fields import Id, Moment, text, whole

SCHEMA = """
CREATE TABLE IF NOT EXISTS ticket_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id),
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    max_per_person INTEGER NOT NULL,
    sales_end INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class NewType(BaseModel):
    name: text(1, 80)
    price_cents: whole(0, 1_000_000)
    quantity: whole(1, 100_000)
    max_per_person: whole(1, 50) = 10
    sales_end: Moment | None = None


class TypeChange(BaseModel):
    name: text(1, 80) | None = None
    price_cents: whole(0, 1_000_000) | None = None
    quantity: whole(1, 100_000) | None = None


def sold(con, type_id: int) -> int:
    """Refunded tickets go back on sale, so they do not count."""
    return con.execute(
        "SELECT COUNT(*) FROM tickets WHERE ticket_type_id = ? AND status != 'refunded'",
        (type_id,),
    ).fetchone()[0]


def type_json(con, kind) -> dict:
    left = kind["quantity"] - sold(con, kind["id"])
    published = events.find_event(con, kind["event_id"])["status"] == "published"
    return {
        "id": kind["id"],
        "name": kind["name"],
        "price_cents": kind["price_cents"],
        "quantity": kind["quantity"],
        "left": left,
        "max_per_person": kind["max_per_person"],
        "sales_end": clock.iso(kind["sales_end"]),
        "on_sale": published and left > 0 and kind["sales_end"] > clock.now(),
    }


def types_json(con, event_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT * FROM ticket_types WHERE event_id = ? ORDER BY id", (event_id,)
    ).fetchall()
    return [type_json(con, row) for row in rows]


def find_type(con, type_id: int):
    row = con.execute("SELECT * FROM ticket_types WHERE id = ?", (type_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Ticket type not found")
    return row


@router.post("/events/{event_id}/ticket-types", status_code=201)
def add_type(event_id: Id, body: NewType, db: Db, user: User):
    with db.write() as con:
        event = events.find_my_event(con, event_id, user)
        if event["status"] == "cancelled" or event["starts_at"] <= clock.now():
            raise HTTPException(409, "This event does not sell tickets any more")
        sales_end = event["starts_at"] if body.sales_end is None else body.sales_end
        if sales_end > event["starts_at"]:
            raise HTTPException(422, "Sales must end before the event starts")
        type_id = con.execute(
            "INSERT INTO ticket_types (event_id, name, price_cents, quantity, max_per_person, "
            "sales_end) VALUES (?, ?, ?, ?, ?, ?)",
            (
                event_id,
                body.name,
                body.price_cents,
                body.quantity,
                body.max_per_person,
                sales_end,
            ),
        ).lastrowid
        return type_json(con, find_type(con, type_id))


@router.patch("/ticket-types/{type_id}")
def change_type(type_id: Id, body: TypeChange, db: Db, user: User):
    """A new price is for new orders only."""
    with db.write() as con:
        old = find_type(con, type_id)
        event = events.find_my_event(con, old["event_id"], user)
        if event["status"] == "cancelled" or event["starts_at"] <= clock.now():
            raise HTTPException(409, "This event does not sell tickets any more")
        new = {**dict(old), **body.model_dump(exclude_none=True)}
        if new["quantity"] < sold(con, type_id):
            raise HTTPException(409, "More tickets than that are already sold")
        con.execute(
            "UPDATE ticket_types SET name = ?, price_cents = ?, quantity = ? WHERE id = ?",
            (new["name"], new["price_cents"], new["quantity"], type_id),
        )
        return type_json(con, find_type(con, type_id))
