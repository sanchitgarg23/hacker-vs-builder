"""The cart. It remembers the price a buyer saw, so that nobody pays a price they did not see."""
from fastapi import APIRouter, Response
from pydantic import BaseModel

from ..core import clock
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import BodyId, Id, Quantity
from ..people.accounts import User
from ..stock import levels
from . import expiry

MOST_LINES = 50

SCHEMA = """
CREATE TABLE IF NOT EXISTS cart_items (
    user_id INTEGER NOT NULL REFERENCES users(id),
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    seen_cents INTEGER NOT NULL,
    added_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, variant_id)
);
"""

router = APIRouter(prefix="/api/cart")


class Item(BaseModel):
    variant_id: BodyId
    quantity: Quantity


class NewQuantity(BaseModel):
    quantity: Quantity


def load(con, user_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT cart_items.variant_id, quantity, seen_cents, variants.price_cents, variants.grams, "
        "variants.name AS variant_name, variants.sku, products.id AS product_id, products.title, "
        "shops.id AS shop_id, shops.name AS shop_name, "
        "(products.status = 'active' AND variants.active = 1 "
        "AND shops.status = 'open' AND shops.suspended = 0) AS on_sale "
        "FROM cart_items JOIN variants ON variants.id = cart_items.variant_id "
        "JOIN products ON products.id = variants.product_id "
        "JOIN shops ON shops.id = products.shop_id "
        "WHERE user_id = ? ORDER BY shops.id, added_at, variants.id",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def ready(con, user_id: int) -> list[dict]:
    """The items, if all of them can be ordered as the buyer saw them."""
    items = load(con, user_id)
    if not items:
        raise conflict("Your cart is empty")
    for item in items:
        if not item["on_sale"]:
            raise conflict(f"{item['title']} is not for sale any more")
        if item["seen_cents"] != item["price_cents"]:
            raise conflict(f"The price of {item['title']} has changed. Look at your cart again")
    return items


def cart_json(con, user_id: int) -> dict:
    items = load(con, user_id)
    lines = [
        {
            "variant_id": item["variant_id"],
            "product_id": item["product_id"],
            "title": item["title"],
            "variant": item["variant_name"],
            "shop": {"id": item["shop_id"], "name": item["shop_name"]},
            "quantity": item["quantity"],
            "seen_cents": item["seen_cents"],
            "price_cents": item["price_cents"],
            "on_sale": bool(item["on_sale"]),
            "available": levels.available(con, item["variant_id"]),
        }
        for item in items
    ]
    total = sum(item["price_cents"] * item["quantity"] for item in items)
    return {"items": lines, "goods_cents": total}


@router.get("")
def show_cart(db: Db, user: User):
    expiry.tidy(db)
    with db.read() as con:
        return cart_json(con, user["id"])


@router.post("/items", status_code=201)
def add_item(body: Item, db: Db, user: User):
    """Adding the same variant again adds to its quantity."""
    with db.write() as con:
        variant = con.execute(
            "SELECT variants.price_cents FROM variants JOIN products ON products.id = product_id "
            "JOIN shops ON shops.id = products.shop_id "
            "WHERE variants.id = ? AND variants.active = 1 AND products.status = 'active' "
            "AND shops.status = 'open' AND shops.suspended = 0",
            (body.variant_id,),
        ).fetchone()
        if variant is None:
            raise missing("Variant")
        old = con.execute(
            "SELECT quantity FROM cart_items WHERE user_id = ? AND variant_id = ?",
            (user["id"], body.variant_id),
        ).fetchone()
        quantity = body.quantity + (old["quantity"] if old else 0)
        if quantity > 1000:
            raise conflict("You can order at most 1000 pieces at a time")
        count = con.execute(
            "SELECT COUNT(*) FROM cart_items WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
        if old is None and count >= MOST_LINES:
            raise conflict(f"A cart can hold at most {MOST_LINES} different things")
        con.execute(
            "INSERT INTO cart_items (user_id, variant_id, quantity, seen_cents, added_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT (user_id, variant_id) "
            "DO UPDATE SET quantity = excluded.quantity, seen_cents = excluded.seen_cents",
            (user["id"], body.variant_id, quantity, variant["price_cents"], clock.now()),
        )
        return cart_json(con, user["id"])


@router.patch("/items/{variant_id}")
def change_quantity(variant_id: Id, body: NewQuantity, db: Db, user: User):
    with db.write() as con:
        changed = con.execute(
            "UPDATE cart_items SET quantity = ? WHERE user_id = ? AND variant_id = ?",
            (body.quantity, user["id"], variant_id),
        ).rowcount
        if not changed:
            raise missing("Cart item")
        return cart_json(con, user["id"])


@router.delete("/items/{variant_id}", status_code=204)
def remove_item(variant_id: Id, db: Db, user: User):
    with db.write() as con:
        con.execute(
            "DELETE FROM cart_items WHERE user_id = ? AND variant_id = ?", (user["id"], variant_id)
        )
    return Response(status_code=204)


@router.post("/accept-prices")
def accept_prices(db: Db, user: User):
    """The buyer has seen the new prices."""
    with db.write() as con:
        con.execute(
            "UPDATE cart_items SET seen_cents = "
            "(SELECT price_cents FROM variants WHERE variants.id = cart_items.variant_id) "
            "WHERE user_id = ?",
            (user["id"],),
        )
        return cart_json(con, user["id"])
