"""Single tickets. The code on a ticket opens the door, so only its holder sees it."""
import secrets

from fastapi import APIRouter, HTTPException

from . import clock, events, ticket_types
from .accounts import User
from .db import Db
from .fields import Id

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    event_id INTEGER NOT NULL REFERENCES events(id),
    ticket_type_id INTEGER NOT NULL REFERENCES ticket_types(id),
    holder_id INTEGER NOT NULL REFERENCES users(id),
    code TEXT NOT NULL UNIQUE,
    price_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'valid',
    used_at INTEGER
);
CREATE INDEX IF NOT EXISTS tickets_by_type ON tickets (ticket_type_id);
"""

router = APIRouter(prefix="/api")


def new_code() -> str:
    return secrets.token_hex(10).upper()


def issue(con, order_id: int, kind, holder_id: int) -> None:
    con.execute(
        "INSERT INTO tickets (order_id, event_id, ticket_type_id, holder_id, code, price_cents) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (order_id, kind["event_id"], kind["id"], holder_id, new_code(), kind["price_cents"]),
    )


def find_ticket(con, ticket_id: int):
    return con.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()


def find_my_ticket(con, ticket_id: int, user: dict):
    ticket = find_ticket(con, ticket_id)
    if ticket is None or ticket["holder_id"] != user["id"]:
        raise HTTPException(404, "Ticket not found")
    return ticket


def find_by_code(con, code: str):
    return con.execute(
        "SELECT * FROM tickets WHERE code = ?", (code.strip().upper(),)
    ).fetchone()


def ticket_json(con, ticket) -> dict:
    event = events.find_event(con, ticket["event_id"])
    kind = ticket_types.find_type(con, ticket["ticket_type_id"])
    return {
        "id": ticket["id"],
        "status": ticket["status"],
        "code": ticket["code"],
        "type": kind["name"],
        "price_cents": ticket["price_cents"],
        "event": {
            "id": event["id"],
            "title": event["title"],
            "venue": event["venue"],
            "starts_at": clock.iso(event["starts_at"]),
            "status": event["status"],
        },
    }


@router.get("/tickets")
def my_tickets(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM tickets WHERE holder_id = ? ORDER BY id", (user["id"],)
        ).fetchall()
        return [ticket_json(con, row) for row in rows]


@router.get("/tickets/{ticket_id}")
def one_ticket(ticket_id: Id, db: Db, user: User):
    with db.read() as con:
        return ticket_json(con, find_my_ticket(con, ticket_id, user))
