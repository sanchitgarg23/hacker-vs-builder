"""Buying tickets."""
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import clock, events, ticket_types, tickets
from .accounts import User
from .db import Db
from .fields import BodyId, whole

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    buyer_id INTEGER NOT NULL REFERENCES users(id),
    event_id INTEGER NOT NULL REFERENCES events(id),
    total_cents INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Line(BaseModel):
    ticket_type_id: BodyId
    quantity: whole(1, 50)


class NewOrder(BaseModel):
    event_id: BodyId
    items: Annotated[list[Line], Field(min_length=1, max_length=20)]


def bought_before(con, type_id: int, user_id: int) -> int:
    """How many tickets of this type the person bought and did not give back."""
    return con.execute(
        "SELECT COUNT(*) FROM tickets JOIN orders ON orders.id = order_id "
        "WHERE ticket_type_id = ? AND buyer_id = ? AND status != 'refunded'",
        (type_id, user_id),
    ).fetchone()[0]


def order_json(con, order) -> dict:
    event = events.find_event(con, order["event_id"])
    rows = con.execute(
        "SELECT ticket_types.name, tickets.price_cents, COUNT(*) AS quantity FROM tickets "
        "JOIN ticket_types ON ticket_types.id = ticket_type_id WHERE order_id = ? "
        "GROUP BY ticket_type_id ORDER BY ticket_type_id",
        (order["id"],),
    ).fetchall()
    return {
        "id": order["id"],
        "event": {"id": event["id"], "title": event["title"]},
        "items": [dict(row) for row in rows],
        "total_cents": order["total_cents"],
        "created_at": clock.iso(order["created_at"]),
    }


@router.get("/orders")
def my_orders(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM orders WHERE buyer_id = ? ORDER BY id DESC", (user["id"],)
        ).fetchall()
        return [order_json(con, row) for row in rows]


@router.post("/orders", status_code=201)
def buy(body: NewOrder, db: Db, user: User):
    now = clock.now()
    quantities: dict[int, int] = {}
    for line in body.items:
        quantities[line.ticket_type_id] = quantities.get(line.ticket_type_id, 0) + line.quantity
    with db.write() as con:
        event = events.find_event(con, body.event_id)
        if not events.was_published(con, event):
            raise HTTPException(404, "Event not found")
        if event["status"] != "published" or event["starts_at"] <= now:
            raise HTTPException(409, "This event does not sell tickets any more")
        kinds = []
        for type_id, quantity in quantities.items():
            kind = ticket_types.find_type(con, type_id)
            if kind["event_id"] != event["id"]:
                raise HTTPException(404, "Ticket type not found")
            if kind["sales_end"] <= now:
                raise HTTPException(409, f"Sales have ended for {kind['name']}")
            if ticket_types.sold(con, type_id) + quantity > kind["quantity"]:
                raise HTTPException(409, f"Not enough tickets left for {kind['name']}")
            if bought_before(con, type_id, user["id"]) + quantity > kind["max_per_person"]:
                raise HTTPException(
                    409, f"One person can buy {kind['max_per_person']} of {kind['name']}"
                )
            kinds.append((kind, quantity))
        total = sum(kind["price_cents"] * quantity for kind, quantity in kinds)
        order_id = con.execute(
            "INSERT INTO orders (buyer_id, event_id, total_cents, created_at) "
            "VALUES (?, ?, ?, ?)",
            (user["id"], event["id"], total, now),
        ).lastrowid
        for kind, quantity in kinds:
            for _ in range(quantity):
                tickets.issue(con, order_id, kind, user["id"])
        order = con.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        return order_json(con, order)
