"""Placing, changing and cancelling orders, and the work of the staff on them."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import catalog, clock, pricing, refunds
from .accounts import User
from .db import Db
from .fields import BodyId, Id, text, whole
from .permissions import is_staff, require_staff

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'unpaid',
    address TEXT NOT NULL,
    code_id INTEGER REFERENCES codes(id),
    prints_cents INTEGER NOT NULL,
    discount_cents INTEGER NOT NULL,
    shipping_cents INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS order_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    picture_id INTEGER REFERENCES pictures(id),
    picture_name TEXT NOT NULL,
    size TEXT NOT NULL REFERENCES sizes(code),
    paper TEXT NOT NULL,
    copies INTEGER NOT NULL,
    unit_cents INTEGER NOT NULL,
    total_cents INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Line(BaseModel):
    picture_id: BodyId
    size: text(1, 20)
    paper: catalog.Paper
    copies: whole(1, 500)


class Basket(BaseModel):
    lines: list[Line] = Field(min_length=1, max_length=30)
    code: text(0, 30) = ""


class Quote(Basket):
    order_id: BodyId | None = None  # when an order is changed, so that it does not compete with itself for its code


class NewOrder(Basket):
    address: text(5, 300)


def order_json(con, order) -> dict:
    lines = con.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY id", (order["id"],)).fetchall()
    code = con.execute("SELECT code FROM codes WHERE id = ?", (order["code_id"],)).fetchone()
    keys = ("id", "status", "address", "prints_cents", "discount_cents", "shipping_cents", "total_cents")
    return {
        **{key: order[key] for key in keys},
        "code": code["code"] if code else None,
        "paid_back_cents": refunds.paid_back(con, order["id"]),
        "created_at": clock.iso(order["created_at"]),
        "lines": [{k: line[k] for k in line.keys() if k not in ("id", "order_id")} for line in lines],
    }


def find_order(con, order_id: int, user: dict):
    """An order for its customer or for the staff."""
    order = con.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order is None or (order["user_id"] != user["id"] and not is_staff(user)):
        raise HTTPException(404, "Order not found")
    return order


def find_own(con, order_id: int, user: dict):
    order = find_order(con, order_id, user)
    if order["user_id"] != user["id"]:
        raise HTTPException(404, "Order not found")
    return order


def require_status(order, *allowed: str) -> None:
    if order["status"] not in allowed:
        raise HTTPException(409, f"This is not possible, because the order is {order['status']}")


def set_status(con, order_id: int, status: str) -> None:
    con.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))


def write_lines(con, order_id: int, lines: list[dict]) -> None:
    con.execute("DELETE FROM order_lines WHERE order_id = ?", (order_id,))
    con.executemany(
        "INSERT INTO order_lines (order_id, picture_id, picture_name, size, paper, copies, unit_cents, total_cents) "
        "VALUES (:order_id, :picture_id, :picture_name, :size, :paper, :copies, :unit_cents, :total_cents)",
        [{**line, "order_id": order_id} for line in lines],
    )


@router.post("/quote")
def quote(body: Quote, db: Db, user: User):
    with db.read() as con:
        if body.order_id:
            require_status(find_own(con, body.order_id, user), "unpaid")
        price = pricing.price_order(con, body.lines, body.code, user, body.order_id)
    return {key: value for key, value in price.items() if key != "code_id"}


@router.post("/orders", status_code=201)
def place(body: NewOrder, db: Db, user: User):
    with db.write() as con:
        price = pricing.price_order(con, body.lines, body.code, user)
        order_id = con.execute(
            "INSERT INTO orders (user_id, address, code_id, prints_cents, discount_cents, shipping_cents, "
            "total_cents, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user["id"], body.address, price["code_id"], price["prints_cents"], price["discount_cents"],
             price["shipping_cents"], price["total_cents"], clock.now()),
        ).lastrowid  # fmt: skip
        write_lines(con, order_id, price["lines"])
        return order_json(con, find_own(con, order_id, user))


@router.put("/orders/{order_id}")
def change(order_id: Id, body: NewOrder, db: Db, user: User):
    with db.write() as con:
        require_status(find_own(con, order_id, user), "unpaid")
        price = pricing.price_order(con, body.lines, body.code, user, order_id)
        con.execute(
            "UPDATE orders SET address = ?, code_id = ?, prints_cents = ?, discount_cents = ?, "
            "shipping_cents = ?, total_cents = ? WHERE id = ?",
            (body.address, price["code_id"], price["prints_cents"], price["discount_cents"],
             price["shipping_cents"], price["total_cents"], order_id),
        )  # fmt: skip
        write_lines(con, order_id, price["lines"])
        return order_json(con, find_own(con, order_id, user))


@router.get("/orders")
def my_orders(db: Db, user: User):
    with db.read() as con:
        rows = con.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()
        return [order_json(con, row) for row in rows]


@router.get("/orders/{order_id}")
def one_order(order_id: Id, db: Db, user: User):
    with db.read() as con:
        return order_json(con, find_order(con, order_id, user))


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: Id, db: Db, user: User):
    with db.write() as con:
        order = find_order(con, order_id, user)
        if is_staff(user):
            require_status(order, "unpaid", "paid", "printing")
        else:
            require_status(order, "unpaid", "paid")
        refunds.pay_back_rest(con, order_id, user, "The order was cancelled")
        set_status(con, order_id, "cancelled")
        return order_json(con, find_order(con, order_id, user))


@router.get("/queue")
def queue(db: Db, user: User):
    require_staff(user)
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM orders WHERE status IN ('paid', 'printing', 'sent') ORDER BY id DESC"
        ).fetchall()
        return [order_json(con, row) for row in rows]


def next_step(db, user: dict, order_id: int, before: str, after: str) -> dict:
    require_staff(user)
    with db.write() as con:
        require_status(find_order(con, order_id, user), before)
        set_status(con, order_id, after)
        return order_json(con, find_order(con, order_id, user))


@router.post("/orders/{order_id}/print")
def start_printing(order_id: Id, db: Db, user: User):
    return next_step(db, user, order_id, "paid", "printing")


@router.post("/orders/{order_id}/send")
def send(order_id: Id, db: Db, user: User):
    return next_step(db, user, order_id, "printing", "sent")
