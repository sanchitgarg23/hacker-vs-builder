"""What the restaurant sees and does with its orders."""
from html import escape
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from . import clock, orders, restaurants, workflow
from .accounts import User
from .db import Db
from .fields import Id
from .permissions import require_owner

router = APIRouter(prefix="/api")

Status = Literal[
    "placed", "accepted", "ready", "on_the_way", "delivered", "rejected", "cancelled"
]


def kitchen_json(con, order) -> dict:
    """An order without the address, because the kitchen does not need it."""
    customer = con.execute(
        "SELECT name FROM users WHERE id = ?", (order["customer_id"],)
    ).fetchone()
    return {
        "id": order["id"],
        "status": order["status"],
        "customer": customer["name"],
        "note": order["note"],
        "items": orders.lines_json(con, order["id"]),
        "income_cents": order["subtotal_cents"] - order["discount_cents"],
        "created_at": clock.iso(order["created_at"]),
    }


def find_kitchen_order(con, order_id: int, user: dict):
    order = orders.find_order(con, order_id)
    require_owner(user, restaurants.find_restaurant(con, order["restaurant_id"]))
    return order


@router.get("/restaurants/{restaurant_id}/orders")
def kitchen_orders(restaurant_id: Id, db: Db, user: User, status: Status | None = None):
    with db.read() as con:
        require_owner(user, restaurants.find_restaurant(con, restaurant_id))
        rows = con.execute(
            "SELECT * FROM orders WHERE restaurant_id = ? AND (? IS NULL OR status = ?) "
            "ORDER BY id",
            (restaurant_id, status, status),
        ).fetchall()
        return [kitchen_json(con, row) for row in rows]


def advance(order_id: int, db: Db, user: dict, status: str) -> dict:
    with db.write() as con:
        workflow.move(con, find_kitchen_order(con, order_id, user), status)
        return kitchen_json(con, orders.find_order(con, order_id))


@router.post("/orders/{order_id}/accept")
def accept(order_id: Id, db: Db, user: User):
    return advance(order_id, db, user, "accepted")


@router.post("/orders/{order_id}/reject")
def reject(order_id: Id, db: Db, user: User):
    return advance(order_id, db, user, "rejected")


@router.post("/orders/{order_id}/ready")
def ready(order_id: Id, db: Db, user: User):
    return advance(order_id, db, user, "ready")


@router.get("/orders/{order_id}/ticket", response_class=HTMLResponse)
def printed_ticket(order_id: Id, db: Db, user: User):
    """A page to print and hang up in the kitchen."""
    with db.read() as con:
        order = kitchen_json(con, find_kitchen_order(con, order_id, user))
    dishes = "".join(
        f"<li>{line['quantity']} x {escape(line['name'])}</li>" for line in order["items"]
    )
    note = f"<p class='note'>Note: {escape(order['note'])}</p>" if order["note"] else ""
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>Order {order['id']}</title>"
        "<style>body { font: 18px sans-serif; } .note { border: 2px solid; padding: 8px; }</style>"
        f"</head><body><h1>Order {order['id']}</h1>"
        f"<p>For {escape(order['customer'])}</p><ul>{dishes}</ul>{note}</body></html>"
    )
