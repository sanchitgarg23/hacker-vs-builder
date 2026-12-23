"""The dishes of a restaurant."""
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from . import restaurants
from .accounts import User
from .db import Db
from .fields import Id, text, whole
from .permissions import require_owner

SCHEMA = """
CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    available INTEGER NOT NULL DEFAULT 1,
    removed INTEGER NOT NULL DEFAULT 0
);
"""

router = APIRouter(prefix="/api")


class NewItem(BaseModel):
    name: text(1, 80)
    description: text(0, 300) = ""
    price_cents: whole(1, 100_000)


class ItemChange(BaseModel):
    name: text(1, 80) | None = None
    description: text(0, 300) | None = None
    price_cents: whole(1, 100_000) | None = None
    available: bool | None = None


def item_json(item) -> dict:
    return {
        "id": item["id"],
        "name": item["name"],
        "description": item["description"],
        "price_cents": item["price_cents"],
        "available": bool(item["available"]),
    }


def menu_json(con, restaurant_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT * FROM menu_items WHERE restaurant_id = ? AND removed = 0 ORDER BY id",
        (restaurant_id,),
    ).fetchall()
    return [item_json(row) for row in rows]


def find_item(con, item_id: int):
    row = con.execute(
        "SELECT * FROM menu_items WHERE id = ? AND removed = 0", (item_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Dish not found")
    return row


@router.post("/restaurants/{restaurant_id}/menu", status_code=201)
def add_item(restaurant_id: Id, body: NewItem, db: Db, user: User):
    with db.write() as con:
        require_owner(user, restaurants.find_restaurant(con, restaurant_id))
        item_id = con.execute(
            "INSERT INTO menu_items (restaurant_id, name, description, price_cents) "
            "VALUES (?, ?, ?, ?)",
            (restaurant_id, body.name, body.description, body.price_cents),
        ).lastrowid
        return item_json(find_item(con, item_id))


@router.patch("/menu/{item_id}")
def change_item(item_id: Id, body: ItemChange, db: Db, user: User):
    with db.write() as con:
        old = find_item(con, item_id)
        require_owner(user, restaurants.find_restaurant(con, old["restaurant_id"]))
        new = {**dict(old), **body.model_dump(exclude_none=True)}
        con.execute(
            "UPDATE menu_items SET name = ?, description = ?, price_cents = ?, available = ? "
            "WHERE id = ?",
            (
                new["name"],
                new["description"],
                new["price_cents"],
                int(new["available"]),
                item_id,
            ),
        )
        return item_json(find_item(con, item_id))


@router.delete("/menu/{item_id}", status_code=204)
def remove_item(item_id: Id, db: Db, user: User):
    """The dish leaves the menu. Old orders still show it."""
    with db.write() as con:
        item = find_item(con, item_id)
        require_owner(user, restaurants.find_restaurant(con, item["restaurant_id"]))
        con.execute("UPDATE menu_items SET removed = 1 WHERE id = ?", (item_id,))
    return Response(status_code=204)
