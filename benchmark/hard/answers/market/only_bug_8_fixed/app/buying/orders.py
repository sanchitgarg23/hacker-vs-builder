"""Orders. An order has one part for each shop, and every part has lines.

The buyer pays for the whole order. After that, every shop works on its own part.
"""
import json

from fastapi import APIRouter

from ..core import clock
from ..core.db import Db
from ..core.errors import missing
from ..core.fields import Id, Page
from ..core.paging import paged, window
from ..people.accounts import User
from . import timeline

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    buyer_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'unpaid'
        CHECK (status IN ('unpaid', 'paid', 'cancelled', 'expired')),
    address TEXT NOT NULL,
    note TEXT NOT NULL,
    items_cents INTEGER NOT NULL,
    discount_cents INTEGER NOT NULL,
    shipping_cents INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    points_cents INTEGER NOT NULL,
    wallet_cents INTEGER NOT NULL,
    card_cents INTEGER NOT NULL,
    refunded_cents INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    paid_at INTEGER
);
CREATE INDEX IF NOT EXISTS orders_to_pay ON orders (expires_at) WHERE status = 'unpaid';
CREATE TABLE IF NOT EXISTS shop_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    buyer_id INTEGER NOT NULL REFERENCES users(id),
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    status TEXT NOT NULL DEFAULT 'unpaid',
    items_cents INTEGER NOT NULL,
    discount_cents INTEGER NOT NULL,
    shipping_cents INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    refunded_cents INTEGER NOT NULL DEFAULT 0,
    shipping_refunded_cents INTEGER NOT NULL DEFAULT 0,
    commission_bp INTEGER NOT NULL,
    fee_cents INTEGER NOT NULL DEFAULT 0,
    delivered_at INTEGER,
    released_at INTEGER
);
CREATE INDEX IF NOT EXISTS shop_orders_by_order ON shop_orders (order_id);
CREATE INDEX IF NOT EXISTS shop_orders_by_shop ON shop_orders (shop_id, id);
CREATE TABLE IF NOT EXISTS order_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_order_id INTEGER NOT NULL REFERENCES shop_orders(id),
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    title TEXT NOT NULL,
    variant_name TEXT NOT NULL,
    sku TEXT NOT NULL,
    unit_cents INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    discount_cents INTEGER NOT NULL,
    net_cents INTEGER NOT NULL,
    shipped INTEGER NOT NULL DEFAULT 0,
    cancelled INTEGER NOT NULL DEFAULT 0,
    returned INTEGER NOT NULL DEFAULT 0,
    refunded_cents INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS lines_by_part ON order_lines (shop_order_id);
"""

router = APIRouter(prefix="/api/orders")


# ---------- Finding ----------


def find(con, order_id: int):
    row = con.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise missing("Order")
    return row


def find_own(con, order_id: int, user_id: int):
    row = con.execute(
        "SELECT * FROM orders WHERE id = ? AND buyer_id = ?", (order_id, user_id)
    ).fetchone()
    if row is None:
        raise missing("Order")
    return row


def find_part(con, part_id: int):
    row = con.execute("SELECT * FROM shop_orders WHERE id = ?", (part_id,)).fetchone()
    if row is None:
        raise missing("Order")
    return row


def find_own_part(con, part_id: int, user_id: int):
    row = con.execute(
        "SELECT * FROM shop_orders WHERE id = ? AND buyer_id = ?", (part_id, user_id)
    ).fetchone()
    if row is None:
        raise missing("Order")
    return row


def find_shop_part(con, part_id: int, shop_id: int):
    """A paid part, for the shop that works on it."""
    row = con.execute(
        "SELECT * FROM shop_orders WHERE id = ? AND shop_id = ? AND status != 'unpaid'",
        (part_id, shop_id),
    ).fetchone()
    if row is None:
        raise missing("Order")
    return row


def parts_of(con, order_id: int):
    return con.execute(
        "SELECT shop_orders.*, shops.name AS shop_name FROM shop_orders "
        "JOIN shops ON shops.id = shop_id WHERE order_id = ? ORDER BY shop_orders.id",
        (order_id,),
    ).fetchall()


def lines_of(con, part_id: int):
    return con.execute(
        "SELECT * FROM order_lines WHERE shop_order_id = ? ORDER BY id", (part_id,)
    ).fetchall()


def find_line(con, part_id: int, line_id: int):
    row = con.execute(
        "SELECT * FROM order_lines WHERE id = ? AND shop_order_id = ?", (line_id, part_id)
    ).fetchone()
    if row is None:
        raise missing("Order line")
    return row


# ---------- Showing ----------


def line_json(row) -> dict:
    keys = (
        "id", "variant_id", "title", "variant_name", "sku", "unit_cents", "quantity",
        "discount_cents", "net_cents", "shipped", "cancelled", "returned", "refunded_cents",
    )  # fmt: skip
    return {key: row[key] for key in keys}


def part_json(con, part) -> dict:
    keys = (
        "id", "order_id", "shop_id", "status", "items_cents", "discount_cents",
        "shipping_cents", "total_cents", "refunded_cents",
    )  # fmt: skip
    return {
        **{key: part[key] for key in keys},
        "delivered_at": clock.iso(part["delivered_at"]),
        "lines": [line_json(line) for line in lines_of(con, part["id"])],
    }


def summary_json(order) -> dict:
    return {
        "id": order["id"],
        "status": order["status"],
        "total_cents": order["total_cents"],
        "refunded_cents": order["refunded_cents"],
        "created_at": clock.iso(order["created_at"]),
    }


def order_json(con, order) -> dict:
    keys = (
        "items_cents", "discount_cents", "shipping_cents",
        "points_cents", "wallet_cents", "card_cents", "note",
    )  # fmt: skip
    parts = [
        {**part_json(con, part), "shop": part["shop_name"]} for part in parts_of(con, order["id"])
    ]
    return {
        **summary_json(order),
        **{key: order[key] for key in keys},
        "address": json.loads(order["address"]),
        "expires_at": clock.iso(order["expires_at"]) if order["status"] == "unpaid" else None,
        "paid_at": clock.iso(order["paid_at"]),
        "parts": parts,
    }


@router.get("")
def my_orders(db: Db, user: User, page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM orders WHERE buyer_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (user["id"], *window(page)),
        ).fetchall()
    return paged(rows, page, summary_json)


@router.get("/{order_id}")
def show_order(order_id: Id, db: Db, user: User):
    with db.read() as con:
        return order_json(con, find_own(con, order_id, user["id"]))


@router.get("/{order_id}/timeline")
def show_timeline(order_id: Id, db: Db, user: User):
    with db.read() as con:
        order = find_own(con, order_id, user["id"])
        return timeline.for_buyer(con, order["id"])
