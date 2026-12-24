"""Paying for an order: points first, then the wallet, and the rest by card."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..buying import orders, timeline
from ..core import clock
from ..core.db import Db
from ..core.errors import conflict, wrong_input
from ..core.fields import Id
from ..people.accounts import User
from ..people.notifications import tell_shop
from . import cards, ledger, points, wallet

router = APIRouter(prefix="/api/orders")


class Payment(BaseModel):
    card: cards.Card | None = None


def settle(con, order) -> None:
    """The money is there: keep it for the shops until the goods have arrived."""
    parts = orders.parts_of(con, order["id"])
    ledger.move(
        con,
        f"order {order['id']} paid",
        {
            "outside:card": -order["card_cents"],
            "wallets": -order["wallet_cents"],
            "points": -order["points_cents"],
            **{f"part:{part['id']}": part["total_cents"] for part in parts},
        },
    )
    con.execute(
        "UPDATE orders SET status = 'paid', paid_at = ? WHERE id = ?", (clock.now(), order["id"])
    )
    con.execute("UPDATE shop_orders SET status = 'new' WHERE order_id = ?", (order["id"],))
    timeline.add(con, order["id"], "The order was paid")
    for part in parts:
        tell_shop(con, part["shop_id"], f"New order {part['id']}")


@router.post("/{order_id}/pay")
def pay(order_id: Id, body: Payment, db: Db, user: User):
    """Paying a paid order again changes nothing. After a declined card, the buyer can try again."""
    with db.write() as con:
        order = orders.find_own(con, order_id, user["id"])
        if order["status"] == "paid":
            return orders.order_json(con, order)
        if order["status"] != "unpaid":
            raise conflict(f"This order is {order['status']}")
        if order["expires_at"] <= clock.now():
            raise conflict("The time to pay for this order is over")
        if order["card_cents"] and body.card is None:
            raise wrong_input("Choose a card for the rest of the price")
        points.take(con, user["id"], order_id, order["points_cents"])
        wallet.take(con, user["id"], order_id, order["wallet_cents"])
        approved = order["card_cents"] == 0 or cards.charge(
            con, user["id"], order_id, order["card_cents"], body.card
        )
        if approved:
            settle(con, order)
            return orders.order_json(con, orders.find(con, order_id))
        points.give_back(con, user["id"], order_id)
        wallet.give_back(con, user["id"], order_id)
        timeline.add(con, order_id, "A card was declined")
    raise HTTPException(402, "The card was declined")
