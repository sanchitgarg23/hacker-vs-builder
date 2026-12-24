"""What everybody can see: search, product details and what is available."""
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from ..buying import expiry
from ..core.db import Db, like
from ..core.errors import missing
from ..core.fields import MAX_CENTS, MAX_ID, Id, Page, Search
from ..core.paging import paged, window
from ..stock import levels
from .categories import Category
from .sorting import SORTS

router = APIRouter(prefix="/api/products")

PriceLimit = Annotated[int | None, Query(ge=0, le=MAX_CENTS)]

VISIBLE = (
    "FROM products JOIN shops ON shops.id = products.shop_id "
    "JOIN variants ON variants.product_id = products.id AND variants.active = 1 "
    "LEFT JOIN (SELECT product_id, AVG(stars) AS stars, COUNT(*) AS reviews FROM reviews "
    "GROUP BY product_id) AS rating ON rating.product_id = products.id "
    "WHERE products.status = 'active' AND shops.status = 'open' AND shops.suspended = 0 "
)


def summary_json(row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "category": row["category"],
        "shop": {"id": row["shop_id"], "name": row["shop_name"]},
        "from_cents": row["from_cents"],
        "stars": round(row["stars"], 1) if row["stars"] is not None else None,
        "reviews": row["reviews"] or 0,
    }


@router.get("")
def search(
    db: Db,
    q: Search = "",
    category: Category | None = None,
    shop_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    min_cents: PriceLimit = None,
    max_cents: PriceLimit = None,
    sort: Literal["newest", "cheapest", "dearest", "best"] = "newest",
    page: Page = 1,
):
    where, values = "", []
    if q:
        where += (
            "AND (casefold(products.title) LIKE ? ESCAPE '!' "
            "OR casefold(products.description) LIKE ? ESCAPE '!') "
        )
        values += [like(q), like(q)]
    if category:
        where += "AND products.category = ? "
        values.append(category)
    if shop_id:
        where += "AND products.shop_id = ? "
        values.append(shop_id)
    if min_cents is not None:
        where += "AND variants.price_cents >= ? "
        values.append(min_cents)
    if max_cents is not None:
        where += "AND variants.price_cents <= ? "
        values.append(max_cents)
    with db.read() as con:
        rows = con.execute(
            "SELECT products.*, shops.name AS shop_name, rating.stars, rating.reviews, "
            f"MIN(variants.price_cents) AS from_cents {VISIBLE} {where} "
            f"GROUP BY products.id ORDER BY {SORTS[sort]} LIMIT ? OFFSET ?",
            (*values, *window(page)),
        ).fetchall()
    return paged(rows, page, summary_json)


@router.get("/{product_id}")
def show_product(product_id: Id, db: Db):
    expiry.tidy(db)
    with db.read() as con:
        row = con.execute(
            "SELECT products.*, shops.name AS shop_name, rating.stars, rating.reviews, "
            f"MIN(variants.price_cents) AS from_cents {VISIBLE} "
            "AND products.id = ? GROUP BY products.id",
            (product_id,),
        ).fetchone()
        if row is None:
            raise missing("Product")
        variants = con.execute(
            "SELECT id, name, sku, price_cents, grams FROM variants "
            "WHERE product_id = ? AND active = 1 ORDER BY id",
            (product_id,),
        ).fetchall()
        return {
            **summary_json(row),
            "description": row["description"],
            "variants": [
                {**dict(variant), "available": levels.available(con, variant["id"])}
                for variant in variants
            ],
        }
