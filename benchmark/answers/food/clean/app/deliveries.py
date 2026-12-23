"""Couriers pick up orders that are ready and deliver them."""
from fastapi import APIRouter, HTTPException

from . import clock, orders, restaurants, workflow
from .accounts import User
from .db import Db
from .fields import Id
from .permissions import require_role

MOST_AT_ONCE = 3

router = APIRouter(prefix="/api/deliveries")


def delivery_json(con, order) -> dict:
    """The address is part of this only while the order is on the way."""
    restaurant = restaurants.find_restaurant(con, order["restaurant_id"])
    return {
        "order_id": order["id"],
        "status": order["status"],
        "restaurant": restaurant["name"],
        "address": order["address"] if order["status"] == "on_the_way" else None,
        "delivery_fee_cents": order["delivery_fee_cents"],
        "changed_at": clock.iso(order["changed_at"]),
    }


def find_delivery(con, order_id: int, user: dict):
    order = orders.find_order(con, order_id)
    if order["courier_id"] != user["id"]:
        raise HTTPException(404, "Order not found")
    return order


@router.get("/open")
def open_deliveries(db: Db, user: User):
    require_role(user, "courier")
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM orders WHERE status = 'ready' ORDER BY changed_at, id"
        ).fetchall()
        return [delivery_json(con, row) for row in rows]


@router.get("")
def my_deliveries(db: Db, user: User):
    require_role(user, "courier")
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM orders WHERE courier_id = ? ORDER BY id DESC", (user["id"],)
        ).fetchall()
        return [delivery_json(con, row) for row in rows]


@router.post("/{order_id}/pick-up")
def pick_up(order_id: Id, db: Db, user: User):
    require_role(user, "courier")
    with db.write() as con:
        busy = con.execute(
            "SELECT COUNT(*) FROM orders WHERE courier_id = ? AND status = 'on_the_way'",
            (user["id"],),
        ).fetchone()[0]
        if busy >= MOST_AT_ONCE:
            raise HTTPException(409, f"Deliver first: you can carry {MOST_AT_ONCE} orders")
        order = orders.find_order(con, order_id)
        workflow.move(con, order, "on_the_way")
        con.execute("UPDATE orders SET courier_id = ? WHERE id = ?", (user["id"], order_id))
        return delivery_json(con, orders.find_order(con, order_id))


@router.post("/{order_id}/delivered")
def delivered(order_id: Id, db: Db, user: User):
    require_role(user, "courier")
    with db.write() as con:
        order = find_delivery(con, order_id, user)
        workflow.move(con, order, "delivered")
        return delivery_json(con, orders.find_order(con, order_id))
