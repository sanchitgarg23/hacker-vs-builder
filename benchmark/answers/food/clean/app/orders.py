"""Customers place orders, change them and follow them."""
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import clock, coupons, restaurants, workflow
from .accounts import User
from .db import Db
from .fields import BodyId, Id, text, whole

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),
    courier_id INTEGER REFERENCES users(id),
    coupon_id INTEGER REFERENCES coupons(id),
    status TEXT NOT NULL DEFAULT 'placed',
    address TEXT NOT NULL,
    note TEXT NOT NULL,
    subtotal_cents INTEGER NOT NULL,
    discount_cents INTEGER NOT NULL,
    delivery_fee_cents INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    changed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS order_items (
    order_id INTEGER NOT NULL REFERENCES orders(id),
    item_id INTEGER NOT NULL REFERENCES menu_items(id),
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    PRIMARY KEY (order_id, item_id)
);
"""

MOST_OF_ONE_DISH = 50

router = APIRouter(prefix="/api")


class Line(BaseModel):
    item_id: BodyId
    quantity: whole(1, MOST_OF_ONE_DISH)


Lines = Annotated[list[Line], Field(min_length=1, max_length=50)]


class NewOrder(BaseModel):
    restaurant_id: BodyId
    items: Lines
    address: text(5, 300)
    note: text(0, 300) = ""
    coupon: text(0, 20) = ""


class OrderChange(BaseModel):
    items: Lines


def price_lines(con, restaurant, lines: list[Line]) -> tuple[list[tuple], int]:
    """The dishes with today's prices, and what they cost together."""
    quantities: dict[int, int] = {}
    for line in lines:
        quantities[line.item_id] = quantities.get(line.item_id, 0) + line.quantity
    priced, subtotal = [], 0
    for item_id, quantity in quantities.items():
        item = con.execute(
            "SELECT * FROM menu_items WHERE id = ? AND restaurant_id = ? AND removed = 0",
            (item_id, restaurant["id"]),
        ).fetchone()
        if item is None:
            raise HTTPException(404, "This dish is not on the menu")
        if not item["available"]:
            raise HTTPException(409, f"{item['name']} is not available now")
        if quantity > MOST_OF_ONE_DISH:
            raise HTTPException(422, f"You can order at most {MOST_OF_ONE_DISH} of one dish")
        priced.append((item_id, item["name"], item["price_cents"], quantity))
        subtotal += item["price_cents"] * quantity
    if subtotal < restaurant["min_order_cents"]:
        raise HTTPException(409, "The order is below the minimum of this restaurant")
    return priced, subtotal


def save_lines(con, order_id: int, priced: list[tuple]) -> None:
    con.execute("DELETE FROM order_items WHERE order_id = ?", (order_id,))
    con.executemany(
        "INSERT INTO order_items (order_id, item_id, name, price_cents, quantity) "
        "VALUES (?, ?, ?, ?, ?)",
        [(order_id, *line) for line in priced],
    )


def lines_json(con, order_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT item_id, name, price_cents, quantity FROM order_items "
        "WHERE order_id = ? ORDER BY item_id",
        (order_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def order_json(con, order) -> dict:
    """An order as its customer sees it."""
    restaurant = restaurants.find_restaurant(con, order["restaurant_id"])
    rating = con.execute(
        "SELECT stars FROM ratings WHERE order_id = ?", (order["id"],)
    ).fetchone()
    return {
        "id": order["id"],
        "restaurant": {"id": restaurant["id"], "name": restaurant["name"]},
        "status": order["status"],
        "address": order["address"],
        "note": order["note"],
        "items": lines_json(con, order["id"]),
        "subtotal_cents": order["subtotal_cents"],
        "discount_cents": order["discount_cents"],
        "delivery_fee_cents": order["delivery_fee_cents"],
        "total_cents": order["total_cents"],
        "stars": rating["stars"] if rating else None,
        "created_at": clock.iso(order["created_at"]),
    }


def find_order(con, order_id: int):
    row = con.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Order not found")
    return row


def find_my_order(con, order_id: int, user: dict):
    order = find_order(con, order_id)
    if order["customer_id"] != user["id"]:
        raise HTTPException(404, "Order not found")
    return order


@router.get("/orders")
def my_orders(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC", (user["id"],)
        ).fetchall()
        return [order_json(con, row) for row in rows]


@router.get("/orders/{order_id}")
def one_order(order_id: Id, db: Db, user: User):
    with db.read() as con:
        return order_json(con, find_my_order(con, order_id, user))


@router.post("/orders", status_code=201)
def place_order(body: NewOrder, db: Db, user: User):
    now = clock.now()
    with db.write() as con:
        restaurant = restaurants.find_restaurant(con, body.restaurant_id)
        if restaurant["owner_id"] == user["id"]:
            raise HTTPException(409, "You cannot order from your own restaurant")
        if not restaurants.takes_orders(restaurant):
            raise HTTPException(409, "This restaurant is closed now")
        priced, subtotal = price_lines(con, restaurant, body.items)
        coupon = None
        if body.coupon:
            coupon = coupons.find_usable(con, restaurant["id"], body.coupon, user["id"])
        discount = coupons.discount(coupon, subtotal)
        fee = restaurant["delivery_fee_cents"]
        order_id = con.execute(
            "INSERT INTO orders (customer_id, restaurant_id, coupon_id, address, note, "
            "subtotal_cents, discount_cents, delivery_fee_cents, total_cents, created_at, "
            "changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user["id"],
                restaurant["id"],
                coupon["id"] if coupon else None,
                body.address,
                body.note,
                subtotal,
                discount,
                fee,
                subtotal - discount + fee,
                now,
                now,
            ),
        ).lastrowid
        save_lines(con, order_id, priced)
        return order_json(con, find_order(con, order_id))


@router.put("/orders/{order_id}/items")
def change_order(order_id: Id, body: OrderChange, db: Db, user: User):
    """Other dishes or quantities, until the restaurant accepts the order."""
    with db.write() as con:
        order = find_my_order(con, order_id, user)
        if order["status"] != "placed":
            raise HTTPException(409, "The restaurant is already working on this order")
        restaurant = restaurants.find_restaurant(con, order["restaurant_id"])
        if not restaurants.takes_orders(restaurant):
            raise HTTPException(409, "This restaurant is closed now")
        priced, subtotal = price_lines(con, restaurant, body.items)
        coupon = None
        if order["coupon_id"] is not None:
            # This order already counts as a use, so only the coupon itself is checked.
            coupon = con.execute(
                "SELECT * FROM coupons WHERE id = ?", (order["coupon_id"],)
            ).fetchone()
            coupons.require_valid(coupon)
        discount = coupons.discount(coupon, subtotal)
        fee = restaurant["delivery_fee_cents"]
        con.execute(
            "UPDATE orders SET subtotal_cents = ?, discount_cents = ?, delivery_fee_cents = ?, "
            "total_cents = ?, changed_at = ? WHERE id = ?",
            (
                subtotal,
                discount,
                fee,
                subtotal - discount + fee,
                clock.now(),
                order_id,
            ),
        )
        save_lines(con, order_id, priced)
        return order_json(con, find_order(con, order_id))


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: Id, db: Db, user: User):
    with db.write() as con:
        workflow.move(con, find_my_order(con, order_id, user), "cancelled")
        return order_json(con, find_order(con, order_id))
