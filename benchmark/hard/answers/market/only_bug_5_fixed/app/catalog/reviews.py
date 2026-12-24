"""Reviews by people who bought the product and got it."""
import sqlite3

from fastapi import APIRouter
from pydantic import BaseModel

from ..core import clock
from ..core.db import Db
from ..core.errors import conflict, forbidden, missing
from ..core.fields import Id, Page, text, whole
from ..core.paging import paged, window
from ..people.accounts import User
from ..people.permissions import MANAGERS, require_team, role_in

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    stars INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5),
    text TEXT NOT NULL,
    answer TEXT,
    created_at INTEGER NOT NULL,
    UNIQUE (product_id, user_id)
);
"""

router = APIRouter(prefix="/api")


Opinion = text(0, 2000)


class NewReview(BaseModel):
    stars: whole(1, 5)
    text: Opinion = ""


class Answer(BaseModel):
    text: text(1, 2000)


def find_product(con, product_id: int):
    row = con.execute(
        "SELECT * FROM products WHERE id = ? AND status != 'draft'", (product_id,)
    ).fetchone()
    if row is None:
        raise missing("Product")
    return row


def has_received(con, user_id: int, product_id: int) -> bool:
    row = con.execute(
        "SELECT 1 FROM shipment_lines JOIN shipments ON shipments.id = shipment_id "
        "JOIN order_lines ON order_lines.id = line_id "
        "JOIN shop_orders ON shop_orders.id = order_lines.shop_order_id "
        "JOIN variants ON variants.id = order_lines.variant_id "
        "WHERE shop_orders.buyer_id = ? AND variants.product_id = ? "
        "AND shipments.delivered_at IS NOT NULL LIMIT 1",
        (user_id, product_id),
    ).fetchone()
    return row is not None


def review_json(row) -> dict:
    return {
        "id": row["id"],
        "by": row["name"],
        "stars": row["stars"],
        "text": row["text"],
        "answer": row["answer"],
        "at": clock.iso(row["created_at"]),
    }


@router.get("/products/{product_id}/reviews")
def list_reviews(product_id: Id, db: Db, page: Page = 1):
    with db.read() as con:
        find_product(con, product_id)
        rows = con.execute(
            "SELECT reviews.*, users.name FROM reviews JOIN users ON users.id = user_id "
            "WHERE product_id = ? ORDER BY reviews.id DESC LIMIT ? OFFSET ?",
            (product_id, *window(page)),
        ).fetchall()
    return paged(rows, page, review_json)


@router.post("/products/{product_id}/reviews", status_code=201)
def write_review(product_id: Id, body: NewReview, db: Db, user: User):
    with db.write() as con:
        product = find_product(con, product_id)
        if role_in(con, product["shop_id"], user["id"]) is not None:
            raise forbidden("You cannot review products of your own shop")
        if not has_received(con, user["id"], product_id):
            raise forbidden("Only buyers who got this product can review it")
        try:
            review_id = con.execute(
                "INSERT INTO reviews (product_id, user_id, stars, text, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (product_id, user["id"], body.stars, body.text, clock.now()),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise conflict("You already reviewed this product")
        row = con.execute(
            "SELECT reviews.*, users.name FROM reviews JOIN users ON users.id = user_id "
            "WHERE reviews.id = ?",
            (review_id,),
        ).fetchone()
        return review_json(row)


@router.put("/reviews/{review_id}/answer", status_code=200)
def answer_review(review_id: Id, body: Answer, db: Db, user: User):
    """The shop can answer in public."""
    with db.write() as con:
        row = con.execute(
            "SELECT reviews.*, users.name, products.shop_id FROM reviews "
            "JOIN users ON users.id = user_id JOIN products ON products.id = product_id "
            "WHERE reviews.id = ?",
            (review_id,),
        ).fetchone()
        if row is None:
            raise missing("Review")
        require_team(con, user, row["shop_id"], MANAGERS)
        con.execute("UPDATE reviews SET answer = ? WHERE id = ?", (body.text, review_id))
        return {**review_json(row), "answer": body.text}
