"""Customers rate a delivered order once."""
import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import clock, orders, restaurants
from .accounts import User
from .db import Db
from .fields import Id, text, whole

SCHEMA = """
CREATE TABLE IF NOT EXISTS ratings (
    order_id INTEGER PRIMARY KEY REFERENCES orders(id),
    stars INTEGER NOT NULL,
    comment TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class NewRating(BaseModel):
    stars: whole(1, 5)
    comment: text(0, 500) = ""


@router.post("/orders/{order_id}/rating", status_code=201)
def rate(order_id: Id, body: NewRating, db: Db, user: User):
    with db.write() as con:
        order = orders.find_my_order(con, order_id, user)
        if order["status"] != "delivered":
            raise HTTPException(409, "You can rate an order when it is delivered")
        try:
            con.execute(
                "INSERT INTO ratings (order_id, stars, comment, created_at) VALUES (?, ?, ?, ?)",
                (order_id, body.stars, body.comment, clock.now()),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "You already rated this order")
        return {"stars": body.stars, "comment": body.comment}


@router.get("/restaurants/{restaurant_id}/ratings")
def ratings(restaurant_id: Id, db: Db):
    """Public and without names."""
    with db.read() as con:
        restaurants.find_restaurant(con, restaurant_id)
        rows = con.execute(
            "SELECT stars, comment, ratings.created_at FROM ratings "
            "JOIN orders ON orders.id = order_id WHERE restaurant_id = ? "
            "ORDER BY ratings.created_at DESC, order_id DESC",
            (restaurant_id,),
        ).fetchall()
        return [{**dict(row), "created_at": clock.iso(row["created_at"])} for row in rows]
