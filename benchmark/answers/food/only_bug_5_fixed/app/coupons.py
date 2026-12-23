"""Coupons. Each restaurant makes its own."""
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints, model_validator

from . import clock, restaurants
from .accounts import User
from .db import Db
from .fields import Id, Moment, whole
from .permissions import require_owner

SCHEMA = """
CREATE TABLE IF NOT EXISTS coupons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),
    code TEXT NOT NULL,
    kind TEXT NOT NULL,
    value INTEGER NOT NULL,
    min_order_cents INTEGER NOT NULL,
    max_uses INTEGER,
    expires_at INTEGER,
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE (restaurant_id, code)
);
"""

router = APIRouter(prefix="/api")

Code = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9]{3,20}$")
]


class NewCoupon(BaseModel):
    code: Code
    kind: Literal["percent", "fixed"]
    value: whole(1, 100_000)
    min_order_cents: whole(0, 1_000_000) = 0
    max_uses: whole(1, 1_000_000) | None = None
    expires_at: Moment | None = None

    @model_validator(mode="after")
    def percent_is_at_most_100(self):
        if self.kind == "percent" and self.value > 100:
            raise ValueError("a percent coupon can be at most 100")
        return self


class CouponChange(BaseModel):
    active: bool


def uses(con, coupon_id: int, customer_id: int | None = None) -> int:
    """How often a coupon was used. Cancelled and rejected orders give it back."""
    query = (
        "SELECT COUNT(*) FROM orders WHERE coupon_id = ? "
        "AND status NOT IN ('cancelled', 'rejected')"
    )
    values = [coupon_id]
    if customer_id is not None:
        query += " AND customer_id = ?"
        values.append(customer_id)
    return con.execute(query, values).fetchone()[0]


def require_valid(coupon) -> None:
    """New and changed orders can only use a coupon that is on and has not ended."""
    if coupon is None or not coupon["active"]:
        raise HTTPException(409, "This coupon is not valid here")
    if coupon["expires_at"] is not None and coupon["expires_at"] <= clock.now():
        raise HTTPException(409, "This coupon has expired")


def find_usable(con, restaurant_id: int, code: str, customer_id: int):
    """The coupon with this code, if this customer can use it for a new order."""
    coupon = con.execute(
        "SELECT * FROM coupons WHERE restaurant_id = ? AND code = ?",
        (restaurant_id, code.strip().upper()),
    ).fetchone()
    require_valid(coupon)
    if coupon["max_uses"] is not None and uses(con, coupon["id"]) >= coupon["max_uses"]:
        raise HTTPException(409, "This coupon has been used up")
    if uses(con, coupon["id"], customer_id) > 0:
        raise HTTPException(409, "You already used this coupon")
    return coupon


def discount(coupon, subtotal: int) -> int:
    """What the coupon takes off the dishes, in cents."""
    if coupon is None:
        return 0
    if subtotal < coupon["min_order_cents"]:
        raise HTTPException(409, "The order is too small for this coupon")
    if coupon["kind"] == "percent":
        return subtotal * coupon["value"] // 100
    return min(coupon["value"], subtotal)


def coupon_json(con, coupon) -> dict:
    return {
        "id": coupon["id"],
        "code": coupon["code"],
        "kind": coupon["kind"],
        "value": coupon["value"],
        "min_order_cents": coupon["min_order_cents"],
        "max_uses": coupon["max_uses"],
        "uses": uses(con, coupon["id"]),
        "expires_at": clock.iso(coupon["expires_at"]),
        "active": bool(coupon["active"]),
    }


@router.get("/restaurants/{restaurant_id}/coupons")
def list_coupons(restaurant_id: Id, db: Db, user: User):
    with db.read() as con:
        require_owner(user, restaurants.find_restaurant(con, restaurant_id))
        rows = con.execute(
            "SELECT * FROM coupons WHERE restaurant_id = ? ORDER BY id", (restaurant_id,)
        ).fetchall()
        return [coupon_json(con, row) for row in rows]


@router.post("/restaurants/{restaurant_id}/coupons", status_code=201)
def add_coupon(restaurant_id: Id, body: NewCoupon, db: Db, user: User):
    with db.write() as con:
        require_owner(user, restaurants.find_restaurant(con, restaurant_id))
        try:
            coupon_id = con.execute(
                "INSERT INTO coupons (restaurant_id, code, kind, value, min_order_cents, "
                "max_uses, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    restaurant_id,
                    body.code,
                    body.kind,
                    body.value,
                    body.min_order_cents,
                    body.max_uses,
                    body.expires_at,
                ),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This code already exists")
        row = con.execute("SELECT * FROM coupons WHERE id = ?", (coupon_id,)).fetchone()
        return coupon_json(con, row)


@router.patch("/coupons/{coupon_id}")
def change_coupon(coupon_id: Id, body: CouponChange, db: Db, user: User):
    with db.write() as con:
        coupon = con.execute("SELECT * FROM coupons WHERE id = ?", (coupon_id,)).fetchone()
        if coupon is None:
            raise HTTPException(404, "Coupon not found")
        require_owner(user, restaurants.find_restaurant(con, coupon["restaurant_id"]))
        con.execute("UPDATE coupons SET active = ? WHERE id = ?", (int(body.active), coupon_id))
        row = con.execute("SELECT * FROM coupons WHERE id = ?", (coupon_id,)).fetchone()
        return coupon_json(con, row)
