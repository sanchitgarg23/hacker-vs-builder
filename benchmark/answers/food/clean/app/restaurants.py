"""Restaurants: what customers see and what the owner can change."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from . import clock, hours, menus
from .accounts import User
from .db import Db, like
from .fields import Id, text, whole
from .permissions import require_owner, require_role

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    opens TEXT NOT NULL,
    closes TEXT NOT NULL,
    min_order_cents INTEGER NOT NULL,
    delivery_fee_cents INTEGER NOT NULL,
    paused INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
"""

SORTS = {
    "name": "name COLLATE NOCASE, id",
    "newest": "created_at DESC, id DESC",
    "delivery_fee": "delivery_fee_cents, name COLLATE NOCASE, id",
}

router = APIRouter(prefix="/api")


class NewRestaurant(BaseModel):
    name: text(1, 80)
    description: text(0, 500) = ""
    opens: hours.TimeOfDay
    closes: hours.TimeOfDay
    min_order_cents: whole(0, 100_000) = 0
    delivery_fee_cents: whole(0, 10_000) = 0


class RestaurantChange(BaseModel):
    name: text(1, 80) | None = None
    description: text(0, 500) | None = None
    opens: hours.TimeOfDay | None = None
    closes: hours.TimeOfDay | None = None
    min_order_cents: whole(0, 100_000) | None = None
    delivery_fee_cents: whole(0, 10_000) | None = None
    paused: bool | None = None


def find_restaurant(con, restaurant_id: int):
    row = con.execute("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Restaurant not found")
    return row


def takes_orders(restaurant) -> bool:
    return not restaurant["paused"] and hours.is_open(restaurant["opens"], restaurant["closes"])


def restaurant_json(con, restaurant) -> dict:
    rating = con.execute(
        "SELECT COUNT(*) AS number, ROUND(AVG(stars), 1) AS average FROM ratings "
        "JOIN orders ON orders.id = order_id WHERE restaurant_id = ?",
        (restaurant["id"],),
    ).fetchone()
    return {
        "id": restaurant["id"],
        "name": restaurant["name"],
        "description": restaurant["description"],
        "opens": restaurant["opens"],
        "closes": restaurant["closes"],
        "min_order_cents": restaurant["min_order_cents"],
        "delivery_fee_cents": restaurant["delivery_fee_cents"],
        "paused": bool(restaurant["paused"]),
        "open_now": takes_orders(restaurant),
        "rating": rating["average"],
        "rating_count": rating["number"],
    }


@router.get("/restaurants")
def list_restaurants(
    db: Db,
    q: Annotated[str, Query(max_length=100)] = "",
    sort: str = "name",
    open_now: bool = False,
):
    if sort not in SORTS:
        raise HTTPException(422, f"Sort by one of: {', '.join(SORTS)}")
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM restaurants WHERE casefold(name) LIKE ? ESCAPE '!' "
            f"OR casefold(description) LIKE ? ESCAPE '!' ORDER BY {SORTS[sort]}",
            (like(q), like(q)),
        ).fetchall()
        found = [restaurant_json(con, row) for row in rows]
    return [r for r in found if r["open_now"]] if open_now else found


@router.get("/restaurants/{restaurant_id}")
def one_restaurant(restaurant_id: Id, db: Db):
    with db.read() as con:
        restaurant = find_restaurant(con, restaurant_id)
        return {**restaurant_json(con, restaurant), "menu": menus.menu_json(con, restaurant_id)}


@router.get("/my/restaurants")
def my_restaurants(db: Db, user: User):
    require_role(user, "restaurant")
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM restaurants WHERE owner_id = ? ORDER BY id", (user["id"],)
        ).fetchall()
        return [restaurant_json(con, row) for row in rows]


@router.post("/restaurants", status_code=201)
def add_restaurant(body: NewRestaurant, db: Db, user: User):
    require_role(user, "restaurant")
    with db.write() as con:
        restaurant_id = con.execute(
            "INSERT INTO restaurants (owner_id, name, description, opens, closes, "
            "min_order_cents, delivery_fee_cents, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user["id"],
                body.name,
                body.description,
                body.opens,
                body.closes,
                body.min_order_cents,
                body.delivery_fee_cents,
                clock.now(),
            ),
        ).lastrowid
        return restaurant_json(con, find_restaurant(con, restaurant_id))


@router.patch("/restaurants/{restaurant_id}")
def change_restaurant(restaurant_id: Id, body: RestaurantChange, db: Db, user: User):
    with db.write() as con:
        old = find_restaurant(con, restaurant_id)
        require_owner(user, old)
        new = {**dict(old), **body.model_dump(exclude_none=True)}
        con.execute(
            "UPDATE restaurants SET name = ?, description = ?, opens = ?, closes = ?, "
            "min_order_cents = ?, delivery_fee_cents = ?, paused = ? WHERE id = ?",
            (
                new["name"],
                new["description"],
                new["opens"],
                new["closes"],
                new["min_order_cents"],
                new["delivery_fee_cents"],
                int(new["paused"]),
                restaurant_id,
            ),
        )
        return restaurant_json(con, find_restaurant(con, restaurant_id))


@router.get("/restaurants/{restaurant_id}/sales")
def sales(restaurant_id: Id, db: Db, user: User, days: Annotated[int, Query(ge=1, le=365)] = 30):
    """Delivered orders of the last days. Delivery fees go to the couriers."""
    since = clock.now() - days * clock.DAY
    with db.read() as con:
        require_owner(user, find_restaurant(con, restaurant_id))
        totals = con.execute(
            "SELECT COUNT(*) AS orders, "
            "COALESCE(SUM(subtotal_cents - discount_cents), 0) AS income_cents, "
            "COALESCE(SUM(discount_cents), 0) AS discount_cents "
            "FROM orders WHERE restaurant_id = ? AND status = 'delivered' AND created_at >= ?",
            (restaurant_id, since),
        ).fetchone()
        best = con.execute(
            "SELECT order_items.name, SUM(quantity) AS sold FROM order_items "
            "JOIN orders ON orders.id = order_id "
            "WHERE restaurant_id = ? AND status = 'delivered' AND created_at >= ? "
            "GROUP BY item_id ORDER BY sold DESC, item_id LIMIT 5",
            (restaurant_id, since),
        ).fetchall()
        return {"days": days, **dict(totals), "best_sellers": [dict(row) for row in best]}
