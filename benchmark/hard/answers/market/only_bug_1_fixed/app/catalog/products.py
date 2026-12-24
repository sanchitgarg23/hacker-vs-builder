"""Products as their shop sees them. Every product has one or more variants, see variants.py."""
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from ..core import audit, clock, markup
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Id, Page, text
from ..core.paging import paged, window
from ..people.accounts import User
from .categories import Category

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    description_html TEXT NOT NULL,
    category TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'archived')),
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS products_by_shop ON products (shop_id);
"""

router = APIRouter(prefix="/api/shops/{shop_id}/products")


class NewProduct(BaseModel):
    title: text(1, 120)
    description: text(0, 5000) = ""
    category: Category = "other"


class ProductChange(BaseModel):
    title: text(1, 120) | None = None
    description: text(0, 5000) | None = None
    category: Category | None = None
    status: Literal["active", "archived"] | None = None


def find(con, shop_id: int, product_id: int):
    row = con.execute(
        "SELECT * FROM products WHERE id = ? AND shop_id = ?", (product_id, shop_id)
    ).fetchone()
    if row is None:
        raise missing("Product")
    return row


def variant_rows(con, product_id: int):
    return con.execute(
        "SELECT * FROM variants WHERE product_id = ? ORDER BY id", (product_id,)
    ).fetchall()


def team_json(con, product) -> dict:
    variants = [
        {
            "id": row["id"],
            "name": row["name"],
            "sku": row["sku"],
            "price_cents": row["price_cents"],
            "grams": row["grams"],
            "active": bool(row["active"]),
        }
        for row in variant_rows(con, product["id"])
    ]
    return {
        "id": product["id"],
        "title": product["title"],
        "description": product["description"],
        "category": product["category"],
        "status": product["status"],
        "created_at": clock.iso(product["created_at"]),
        "variants": variants,
    }


def insert(con, shop_id: int, title: str, description: str, category: str) -> int:
    return con.execute(
        "INSERT INTO products (shop_id, title, description, description_html, category, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (shop_id, title, description, markup.to_html(description), category, clock.now()),
    ).lastrowid


def update(con, product, changes: dict) -> None:
    new = {**dict(product), **changes}
    con.execute(
        "UPDATE products SET title = ?, description = ?, description_html = ?, category = ?, "
        "status = ? WHERE id = ?",
        (
            new["title"],
            new["description"],
            markup.to_html(new["description"]),
            new["category"],
            new["status"],
            product["id"],
        ),
    )


@router.get("")
def list_products(shop_id: Id, db: Db, page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM products WHERE shop_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (shop_id, *window(page)),
        ).fetchall()
        return paged(rows, page, lambda row: team_json(con, row))


@router.post("", status_code=201)
def add_product(shop_id: Id, body: NewProduct, db: Db, user: User):
    """A new product is a draft. It needs a variant before it can be sold."""
    with db.write() as con:
        product_id = insert(con, shop_id, body.title, body.description, body.category)
        audit.write(con, shop_id, user["id"], "added a product", body.title)
        return team_json(con, find(con, shop_id, product_id))


@router.get("/{product_id}")
def show_product(shop_id: Id, product_id: Id, db: Db):
    with db.read() as con:
        return team_json(con, find(con, shop_id, product_id))


@router.patch("/{product_id}")
def change_product(shop_id: Id, product_id: Id, body: ProductChange, db: Db, user: User):
    with db.write() as con:
        product = find(con, shop_id, product_id)
        changes = body.model_dump(exclude_none=True)
        if changes.get("status") == "active" and not variant_rows(con, product_id):
            raise conflict("Add a variant with a price first")
        update(con, product, changes)
        audit.write(con, shop_id, user["id"], "changed a product", product["title"])
        return team_json(con, find(con, shop_id, product_id))
