"""Paying tickets back. The money goes to the person who bought the ticket."""
from fastapi import APIRouter, HTTPException

from . import clock, events, tickets
from .accounts import User
from .db import Db
from .fields import Id

SCHEMA = """
CREATE TABLE IF NOT EXISTS refunds (
    ticket_id INTEGER PRIMARY KEY REFERENCES tickets(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    cents INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
"""

LAST_REFUND = 24 * clock.HOUR

router = APIRouter(prefix="/api")


def pay_back(con, ticket) -> None:
    buyer = con.execute(
        "SELECT buyer_id FROM orders WHERE id = ?", (ticket["order_id"],)
    ).fetchone()
    con.execute("UPDATE tickets SET status = 'refunded' WHERE id = ?", (ticket["id"],))
    con.execute(
        "INSERT INTO refunds (ticket_id, user_id, cents, created_at) VALUES (?, ?, ?, ?)",
        (ticket["id"], buyer["buyer_id"], ticket["price_cents"], clock.now()),
    )


def refund_whole_event(con, event_id: int) -> None:
    con.execute(
        "UPDATE transfers SET status = 'withdrawn' WHERE status = 'pending' "
        "AND ticket_id IN (SELECT id FROM tickets WHERE event_id = ?)",
        (event_id,),
    )
    rows = con.execute(
        "SELECT * FROM tickets WHERE event_id = ? AND status IN ('valid', 'transferring', 'used')",
        (event_id,),
    ).fetchall()
    for ticket in rows:
        pay_back(con, ticket)


@router.get("/refunds")
def my_refunds(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT refunds.ticket_id, refunds.cents, refunds.created_at, events.title AS event "
            "FROM refunds JOIN tickets ON tickets.id = ticket_id "
            "JOIN events ON events.id = event_id WHERE refunds.user_id = ? "
            "ORDER BY refunds.created_at, ticket_id",
            (user["id"],),
        ).fetchall()
        return [{**dict(row), "created_at": clock.iso(row["created_at"])} for row in rows]


@router.post("/tickets/{ticket_id}/refund")
def refund(ticket_id: Id, db: Db, user: User):
    with db.write() as con:
        ticket = tickets.find_my_ticket(con, ticket_id, user)
        event = events.find_event(con, ticket["event_id"])
        buyer = con.execute(
            "SELECT buyer_id FROM orders WHERE id = ?", (ticket["order_id"],)
        ).fetchone()
        if buyer["buyer_id"] != user["id"]:
            raise HTTPException(409, "Only the person who bought a ticket can return it")
        if ticket["status"] in ("used", "refunded"):
            raise HTTPException(409, "This ticket cannot be returned")
        if event["starts_at"] - clock.now() < LAST_REFUND:
            raise HTTPException(409, "Tickets can be returned until 24 hours before the event")
        pay_back(con, ticket)
        return {"ticket_id": ticket_id, "refund_cents": ticket["price_cents"]}
