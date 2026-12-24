"""Variants of a product, like sizes and colours. Each has its own price, weight and stock."""
import sqlite3

from fastapi import APIRouter
from pydantic import BaseModel

from ..core import audit
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Id, Price, text, whole
from ..people.accounts import User
from . import products, wishlist

MOST = 100

SCHEMA = """
CREATE TABLE IF NOT EXISTS variants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    name TEXT NOT NULL,
    sku TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    grams INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE (shop_id, sku)
);
CREATE INDEX IF NOT EXISTS variants_by_product ON variants (product_id);
"""

router = APIRouter(prefix="/api/shops/{shop_id}")

Sku = text(1, 40)
Grams = whole(0, 1_000_000)


class NewVariant(BaseModel):
    name: text(1, 80) = "Standard"
    sku: Sku
    price_cents: Price
    grams: Grams = 0


class VariantChange(BaseModel):
    name: text(1, 80) | None = None
    price_cents: Price | None = None
    grams: Grams | None = None
    active: bool | None = None


def find(con, shop_id: int, variant_id: int):
    row = con.execute(
        "SELECT * FROM variants WHERE id = ? AND shop_id = ?", (variant_id, shop_id)
    ).fetchone()
    if row is None:
        raise missing("Variant")
    return row


def insert(con, shop_id: int, product_id: int, name: str, sku: str, price: int, grams: int) -> int:
    try:
        return con.execute(
            "INSERT INTO variants (product_id, shop_id, name, sku, price_cents, grams) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (product_id, shop_id, name, sku, price, grams),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise conflict(f"The SKU {sku} is already used in this shop")


def update(con, variant, changes: dict) -> None:
    new = {**dict(variant), **changes}
    con.execute(
        "UPDATE variants SET name = ?, price_cents = ?, grams = ?, active = ? WHERE id = ?",
        (new["name"], new["price_cents"], new["grams"], int(new["active"]), variant["id"]),
    )
    if new["price_cents"] < variant["price_cents"]:
        wishlist.tell_about_lower_price(con, variant["id"], new["price_cents"])


@router.post("/products/{product_id}/variants", status_code=201)
def add_variant(shop_id: Id, product_id: Id, body: NewVariant, db: Db, user: User):
    with db.write() as con:
        product = products.find(con, shop_id, product_id)
        if len(products.variant_rows(con, product_id)) >= MOST:
            raise conflict(f"A product can have at most {MOST} variants")
        insert(con, shop_id, product_id, body.name, body.sku, body.price_cents, body.grams)
        audit.write(con, shop_id, user["id"], "added a variant", f"{product['title']}: {body.name}")
        return products.team_json(con, product)


@router.patch("/variants/{variant_id}")
def change_variant(shop_id: Id, variant_id: Id, body: VariantChange, db: Db, user: User):
    with db.write() as con:
        variant = find(con, shop_id, variant_id)
        update(con, variant, body.model_dump(exclude_none=True))
        audit.write(con, shop_id, user["id"], "changed a variant", variant["sku"])
        return products.team_json(con, products.find(con, shop_id, variant["product_id"]))
