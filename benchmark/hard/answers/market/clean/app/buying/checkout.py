"""Turns a cart into an order. The goods are held for the buyer until the order is paid."""
import json

from fastapi import APIRouter
from pydantic import BaseModel

from ..core import clock, idempotency
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import BodyId, Cents, text
from ..money import points, wallet
from ..people import addresses
from ..people.accounts import User
from ..stock import reservations
from . import cart, coupons, expiry, orders, pricing, timeline

router = APIRouter(prefix="/api/checkout")


class Checkout(BaseModel):
    address_id: BodyId
    coupon: text(1, 30) | None = None
    points: Cents = 0
    wallet_cents: Cents = 0
    note: text(0, 500) = ""


class QuoteRequest(BaseModel):
    address_id: BodyId
    coupon: text(1, 30) | None = None


def check_balances(con, user_id: int, body: Checkout, total: int) -> None:
    # The balance can be below zero. That does not matter for an order without points.
    if body.points and body.points > points.balance(con, user_id):
        raise conflict("You do not have so many points")
    if body.wallet_cents > wallet.balance(con, user_id):
        raise conflict("There is not so much money in your wallet")
    if body.points + body.wallet_cents > total:
        raise conflict("This is more than the order costs")


def store_part(con, order_id: int, buyer_id: int, part: dict) -> None:
    commission = con.execute(
        "SELECT commission_bp FROM shops WHERE id = ?", (part["shop_id"],)
    ).fetchone()["commission_bp"]
    part_id = con.execute(
        "INSERT INTO shop_orders (order_id, buyer_id, shop_id, items_cents, discount_cents, "
        "shipping_cents, total_cents, commission_bp) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            order_id,
            buyer_id,
            part["shop_id"],
            part["items_cents"],
            part["discount_cents"],
            part["shipping_cents"],
            part["total_cents"],
            commission,
        ),
    ).lastrowid
    for item in part["items"]:
        net = item["seen_cents"] * item["quantity"] - item["discount_cents"]
        line_id = con.execute(
            "INSERT INTO order_lines (shop_order_id, variant_id, title, variant_name, sku, "
            "unit_cents, quantity, discount_cents, net_cents) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                part_id,
                item["variant_id"],
                item["title"],
                item["variant_name"],
                item["sku"],
                item["seen_cents"],
                item["quantity"],
                item["discount_cents"],
                net,
            ),
        ).lastrowid
        reservations.reserve(con, line_id, item["variant_id"], item["quantity"], item["title"])


@router.post("/quote")
def show_quote(body: QuoteRequest, db: Db, user: User):
    """What the cart would cost, without ordering it."""
    with db.read() as con:
        address = addresses.find_own(con, body.address_id, user["id"])
        items = cart.ready(con, user["id"])
        quote = pricing.quote(con, user["id"], items, address["country"], body.coupon)
    keys = ("items_cents", "discount_cents", "shipping_cents", "total_cents")
    parts = [
        {"shop": part["shop_name"], **{key: part[key] for key in keys}} for part in quote["parts"]
    ]
    return {**{key: quote[key] for key in keys}, "parts": parts}


@router.post("", status_code=201)
def place_order(body: Checkout, db: Db, user: User, key: idempotency.Key = None):
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], "checkout", key, body)
        if done is not None:
            return done
        expiry.close_overdue(con)
        address = addresses.find_own(con, body.address_id, user["id"])
        items = cart.ready(con, user["id"])
        quote = pricing.quote(con, user["id"], items, address["country"], body.coupon)
        total = quote["total_cents"]
        check_balances(con, user["id"], body, total)
        now = clock.now()
        order_id = con.execute(
            "INSERT INTO orders (buyer_id, address, note, items_cents, discount_cents, "
            "shipping_cents, total_cents, points_cents, wallet_cents, card_cents, created_at, "
            "expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user["id"],
                json.dumps(addresses.address_json(address)),
                body.note,
                quote["items_cents"],
                quote["discount_cents"],
                quote["shipping_cents"],
                total,
                body.points,
                body.wallet_cents,
                total - body.points - body.wallet_cents,
                now,
                now + expiry.TIME_TO_PAY,
            ),
        ).lastrowid
        for part in quote["parts"]:
            store_part(con, order_id, user["id"], part)
        if quote["coupon_id"] is not None:
            coupons.use(con, quote["coupon_id"], user["id"], order_id)
        con.execute("DELETE FROM cart_items WHERE user_id = ?", (user["id"],))
        timeline.add(con, order_id, "The order was placed")
        answer = orders.order_json(con, orders.find(con, order_id))
        return idempotency.remember(con, user["id"], "checkout", key, body, answer)
