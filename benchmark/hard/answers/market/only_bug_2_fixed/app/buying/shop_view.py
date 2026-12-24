"""Orders as a shop sees them: only its own part, and only after the buyer paid."""
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from ..core import clock
from ..core.db import Db
from ..core.fields import Id, Page
from ..core.paging import paged, window
from . import orders, timeline

router = APIRouter(prefix="/api/shops/{shop_id}/orders")

Status = Annotated[
    Literal["new", "partly_sent", "sent", "delivered", "cancelled"] | None, Query()
]


def shop_order_json(con, part) -> dict:
    order = orders.find(con, part["order_id"])
    buyer = con.execute("SELECT name FROM users WHERE id = ?", (part["buyer_id"],)).fetchone()
    return {
        **orders.part_json(con, part),
        "buyer": buyer["name"],
        "address": json.loads(order["address"]),
        "note": order["note"],
        "paid_at": clock.iso(order["paid_at"]),
        "fee_cents": part["fee_cents"],
    }


@router.get("")
def list_orders(shop_id: Id, db: Db, status: Status = None, page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT shop_orders.*, users.name AS buyer FROM shop_orders "
            "JOIN users ON users.id = buyer_id "
            "WHERE shop_id = ? AND status != 'unpaid' AND (? IS NULL OR status = ?) "
            "ORDER BY shop_orders.id DESC LIMIT ? OFFSET ?",
            (shop_id, status, status, *window(page)),
        ).fetchall()
    keys = ("id", "status", "buyer", "total_cents", "refunded_cents")
    return paged(rows, page, lambda row: {key: row[key] for key in keys})


@router.get("/{part_id}")
def show_order(shop_id: Id, part_id: Id, db: Db):
    with db.read() as con:
        part = orders.find_shop_part(con, part_id, shop_id)
        return {**shop_order_json(con, part), "timeline": timeline.for_shop(con, part_id)}
