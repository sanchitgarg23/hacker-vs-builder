"""Cancelling: an unpaid order as a whole, or what a shop has not sent yet from a paid one."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import Id, text
from ..delivery import fulfilment
from ..money import refunds
from ..people.accounts import User
from ..people.notifications import tell, tell_shop
from ..stock import reservations
from . import expiry, lines, orders, timeline

buyer_router = APIRouter(prefix="/api")
shop_router = APIRouter(prefix="/api/shops/{shop_id}/orders")


class Reason(BaseModel):
    reason: text(1, 500)


def cancel_rest(con, part_id: int, who: str) -> int:
    """Cancel every piece that was not sent, and pay back what it cost. Returns the amount.

    Shipping is paid back only if nothing was sent at all.
    """
    part = orders.find_part(con, part_id)
    pieces, sent = [], 0
    for line in orders.lines_of(con, part_id):
        rest = lines.waiting(line)
        sent += line["shipped"]
        if rest == 0:
            continue
        pieces.append((line["id"], min(lines.value(line, rest), lines.left(line))))
        reservations.release(con, line["id"])
        con.execute(
            "UPDATE order_lines SET cancelled = cancelled + ? WHERE id = ?", (rest, line["id"])
        )
    if not pieces:
        raise conflict("Everything was sent already")
    if sent == 0:
        pieces.append((None, part["shipping_cents"] - part["shipping_refunded_cents"]))
    timeline.add(con, part["order_id"], f"{who} cancelled what was not sent yet", part_id)
    amount = refunds.pay_back(con, part_id, pieces, "Cancelled")
    fulfilment.refresh(con, part_id)
    return amount


@buyer_router.post("/orders/{order_id}/cancel")
def cancel_unpaid(order_id: Id, db: Db, user: User):
    with db.write() as con:
        order = orders.find_own(con, order_id, user["id"])
        if order["status"] != "unpaid":
            raise conflict("Only an unpaid order can be cancelled as a whole")
        expiry.close_unpaid(con, order_id, "cancelled")
        return orders.order_json(con, orders.find(con, order_id))


@buyer_router.post("/parts/{part_id}/cancel")
def cancel_as_buyer(part_id: Id, db: Db, user: User):
    with db.write() as con:
        part = orders.find_own_part(con, part_id, user["id"])
        if part["status"] == "unpaid":
            raise conflict("Cancel the whole order instead")
        cancel_rest(con, part_id, "The buyer")
        tell_shop(con, part["shop_id"], f"The buyer cancelled order {part_id}")
        return orders.part_json(con, orders.find_part(con, part_id))


@shop_router.post("/{part_id}/cancel")
def cancel_as_shop(shop_id: Id, part_id: Id, body: Reason, db: Db):
    with db.write() as con:
        part = orders.find_shop_part(con, part_id, shop_id)
        cancel_rest(con, part_id, "The shop")
        tell(con, part["buyer_id"], f"The shop cancelled order {part_id}: {body.reason}")
        return orders.part_json(con, orders.find_part(con, part_id))
