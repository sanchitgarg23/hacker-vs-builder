"""Coupons. A shop makes them for its own goods, the marketplace makes them for everything."""
import sqlite3
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, model_validator

from ..core import audit, cents, clock
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Cents, Id, Moment, Price, text, whole
from ..people.accounts import User

SCHEMA = """
CREATE TABLE IF NOT EXISTS coupons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER REFERENCES shops(id),
    code TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('percent', 'fixed')),
    value INTEGER NOT NULL,
    min_cents INTEGER NOT NULL,
    max_uses INTEGER,
    starts_at INTEGER,
    ends_at INTEGER,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS coupon_uses (
    coupon_id INTEGER NOT NULL REFERENCES coupons(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_id INTEGER NOT NULL REFERENCES orders(id),
    PRIMARY KEY (coupon_id, user_id)
);
"""

shop_router = APIRouter(prefix="/api/shops/{shop_id}/coupons")
market_router = APIRouter(prefix="/api/admin/coupons")


class NewCoupon(BaseModel):
    code: text(3, 30)
    kind: Literal["percent", "fixed"]
    value: Price
    min_cents: Cents = 0
    max_uses: whole(1, 1_000_000) | None = None
    starts_at: Moment | None = None
    ends_at: Moment | None = None

    @model_validator(mode="after")
    def possible(self):
        if self.kind == "percent" and self.value > 100:
            raise ValueError("a percentage cannot be more than 100")
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("the end must be after the start")
        return self


class CouponChange(BaseModel):
    active: bool


def coupon_json(con, row) -> dict:
    return {
        "id": row["id"],
        "code": row["code"],
        "kind": row["kind"],
        "value": row["value"],
        "min_cents": row["min_cents"],
        "max_uses": row["max_uses"],
        "uses": count_uses(con, row["id"]),
        "starts_at": clock.iso(row["starts_at"]),
        "ends_at": clock.iso(row["ends_at"]),
        "active": bool(row["active"]),
    }


def count_uses(con, coupon_id: int) -> int:
    return con.execute(
        "SELECT COUNT(*) FROM coupon_uses WHERE coupon_id = ?", (coupon_id,)
    ).fetchone()[0]


def find_usable(con, code: str, user_id: int):
    """The coupon with this code, if this buyer can use it now."""
    coupon = con.execute("SELECT * FROM coupons WHERE code = ?", (code.upper(),)).fetchone()
    if coupon is None or not coupon["active"]:
        raise conflict("This coupon is not valid")
    now = clock.now()
    if coupon["starts_at"] is not None and now < coupon["starts_at"]:
        raise conflict("This coupon is not valid yet")
    if coupon["ends_at"] is not None and now >= coupon["ends_at"]:
        raise conflict("This coupon has ended")
    used = con.execute(
        "SELECT 1 FROM coupon_uses WHERE coupon_id = ? AND user_id = ?", (coupon["id"], user_id)
    ).fetchone()
    if used:
        raise conflict("You have already used this coupon")
    if coupon["max_uses"] is not None and count_uses(con, coupon["id"]) >= coupon["max_uses"]:
        raise conflict("This coupon is used up")
    return coupon


def discounts(coupon, items: list[dict]) -> list[int]:
    """The discount for each item of a cart, in the same order."""
    amounts = [
        item["seen_cents"] * item["quantity"] if coupon["shop_id"] in (None, item["shop_id"]) else 0
        for item in items
    ]
    goods = sum(amounts)
    if goods == 0:
        raise conflict("This coupon is for another shop")
    if goods < coupon["min_cents"]:
        raise conflict(f"This coupon needs an order of {cents.show(coupon['min_cents'])}")
    if coupon["kind"] == "percent":
        amount = cents.percent(goods, coupon["value"] * 100)
    else:
        amount = min(coupon["value"], goods)
    return cents.split(amount, amounts)


def use(con, coupon_id: int, user_id: int, order_id: int) -> None:
    con.execute(
        "INSERT INTO coupon_uses (coupon_id, user_id, order_id) VALUES (?, ?, ?)",
        (coupon_id, user_id, order_id),
    )


def give_back(con, order_id: int) -> None:
    """The order was never paid, so the buyer can use the coupon again."""
    con.execute("DELETE FROM coupon_uses WHERE order_id = ?", (order_id,))


def insert(con, shop_id: int | None, body: NewCoupon):
    try:
        coupon_id = con.execute(
            "INSERT INTO coupons (shop_id, code, kind, value, min_cents, max_uses, starts_at, ends_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                shop_id,
                body.code.upper(),
                body.kind,
                body.value,
                body.min_cents,
                body.max_uses,
                body.starts_at,
                body.ends_at,
            ),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise conflict("This code is already used")
    return con.execute("SELECT * FROM coupons WHERE id = ?", (coupon_id,)).fetchone()


def switch(con, shop_id: int | None, coupon_id: int, active: bool):
    changed = con.execute(
        "UPDATE coupons SET active = ? WHERE id = ? AND shop_id IS ?",
        (int(active), coupon_id, shop_id),
    ).rowcount
    if not changed:
        raise missing("Coupon")
    return con.execute("SELECT * FROM coupons WHERE id = ?", (coupon_id,)).fetchone()


@shop_router.get("")
def shop_coupons(shop_id: Id, db: Db):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM coupons WHERE shop_id = ? ORDER BY id DESC", (shop_id,)
        ).fetchall()
        return [coupon_json(con, row) for row in rows]


@shop_router.post("", status_code=201)
def add_shop_coupon(shop_id: Id, body: NewCoupon, db: Db, user: User):
    with db.write() as con:
        coupon = insert(con, shop_id, body)
        audit.write(con, shop_id, user["id"], "added a coupon", coupon["code"])
        return coupon_json(con, coupon)


@shop_router.patch("/{coupon_id}")
def switch_shop_coupon(shop_id: Id, coupon_id: Id, body: CouponChange, db: Db, user: User):
    with db.write() as con:
        coupon = switch(con, shop_id, coupon_id, body.active)
        audit.write(con, shop_id, user["id"], "switched a coupon", coupon["code"])
        return coupon_json(con, coupon)


@market_router.get("")
def market_coupons(db: Db):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM coupons WHERE shop_id IS NULL ORDER BY id DESC"
        ).fetchall()
        return [coupon_json(con, row) for row in rows]


@market_router.post("", status_code=201)
def add_market_coupon(body: NewCoupon, db: Db):
    with db.write() as con:
        return coupon_json(con, insert(con, None, body))


@market_router.patch("/{coupon_id}")
def switch_market_coupon(coupon_id: Id, body: CouponChange, db: Db):
    with db.write() as con:
        return coupon_json(con, switch(con, None, coupon_id, body.active))
