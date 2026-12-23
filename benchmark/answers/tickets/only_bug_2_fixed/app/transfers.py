"""Giving a ticket to somebody else. The other person has to accept it."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import clock, events, tickets
from .accounts import User
from .db import Db
from .fields import Email, Id

SCHEMA = """
CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    from_id INTEGER NOT NULL REFERENCES users(id),
    to_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'pending',
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class NewTransfer(BaseModel):
    email: Email


def transfer_json(con, transfer) -> dict:
    ticket = tickets.find_ticket(con, transfer["ticket_id"])
    event = events.find_event(con, ticket["event_id"])
    names = {
        row["id"]: row["name"]
        for row in con.execute(
            "SELECT id, name FROM users WHERE id IN (?, ?)",
            (transfer["from_id"], transfer["to_id"]),
        )
    }
    return {
        "id": transfer["id"],
        "ticket_id": ticket["id"],
        "event": {"id": event["id"], "title": event["title"]},
        "from": names[transfer["from_id"]],
        "to": names[transfer["to_id"]],
        "status": transfer["status"],
        "created_at": clock.iso(transfer["created_at"]),
    }


def find_transfer(con, transfer_id: int, user: dict, side: str):
    """A pending transfer. The side is from_id for the sender and to_id for the receiver."""
    row = con.execute("SELECT * FROM transfers WHERE id = ?", (transfer_id,)).fetchone()
    if row is None or row[side] != user["id"]:
        raise HTTPException(404, "Transfer not found")
    if row["status"] != "pending":
        raise HTTPException(409, "This transfer is already closed")
    return row


def close(con, transfer, status: str) -> dict:
    con.execute("UPDATE transfers SET status = ? WHERE id = ?", (status, transfer["id"]))
    row = con.execute("SELECT * FROM transfers WHERE id = ?", (transfer["id"],)).fetchone()
    return transfer_json(con, row)


@router.get("/transfers")
def my_transfers(db: Db, user: User):
    """Transfers that wait for an answer: the ones I sent and the ones I received."""
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM transfers WHERE status = 'pending' AND (from_id = ? OR to_id = ?) "
            "ORDER BY id",
            (user["id"], user["id"]),
        ).fetchall()
        return {
            "sent": [transfer_json(con, row) for row in rows if row["from_id"] == user["id"]],
            "received": [transfer_json(con, row) for row in rows if row["to_id"] == user["id"]],
        }


@router.post("/tickets/{ticket_id}/transfer", status_code=201)
def send(ticket_id: Id, body: NewTransfer, db: Db, user: User):
    with db.write() as con:
        ticket = tickets.find_my_ticket(con, ticket_id, user)
        event = events.find_event(con, ticket["event_id"])
        if ticket["status"] != "valid" or event["starts_at"] <= clock.now():
            raise HTTPException(409, "This ticket cannot be transferred")
        receiver = con.execute("SELECT id FROM users WHERE email = ?", (body.email,)).fetchone()
        if receiver is None:
            raise HTTPException(404, "Nobody has an account with this email")
        if receiver["id"] == user["id"]:
            raise HTTPException(409, "You already hold this ticket")
        con.execute("UPDATE tickets SET status = 'transferring' WHERE id = ?", (ticket_id,))
        transfer_id = con.execute(
            "INSERT INTO transfers (ticket_id, from_id, to_id, created_at) VALUES (?, ?, ?, ?)",
            (ticket_id, user["id"], receiver["id"], clock.now()),
        ).lastrowid
        row = con.execute("SELECT * FROM transfers WHERE id = ?", (transfer_id,)).fetchone()
        return transfer_json(con, row)


@router.post("/transfers/{transfer_id}/accept")
def accept(transfer_id: Id, db: Db, user: User):
    """The ticket gets a new code, so the old holder cannot use it any more."""
    with db.write() as con:
        transfer = find_transfer(con, transfer_id, user, "to_id")
        con.execute(
            "UPDATE tickets SET holder_id = ?, code = ?, status = 'valid' WHERE id = ?",
            (user["id"], tickets.new_code(), transfer["ticket_id"]),
        )
        return close(con, transfer, "accepted")


def give_back(con, transfer) -> None:
    con.execute("UPDATE tickets SET status = 'valid' WHERE id = ?", (transfer["ticket_id"],))


@router.post("/transfers/{transfer_id}/decline")
def decline(transfer_id: Id, db: Db, user: User):
    with db.write() as con:
        transfer = find_transfer(con, transfer_id, user, "to_id")
        give_back(con, transfer)
        return close(con, transfer, "declined")


@router.post("/transfers/{transfer_id}/withdraw")
def withdraw(transfer_id: Id, db: Db, user: User):
    with db.write() as con:
        transfer = find_transfer(con, transfer_id, user, "from_id")
        give_back(con, transfer)
        return close(con, transfer, "withdrawn")
