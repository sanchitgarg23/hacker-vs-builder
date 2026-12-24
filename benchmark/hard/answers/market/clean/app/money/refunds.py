"""Paying money back to a buyer. All refunds of the site go through pay_back()."""
from fastapi import APIRouter

from ..buying import lines, orders, timeline
from ..core import cents, clock
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import Id
from ..people.accounts import User
from ..people.notifications import tell
from . import cards, fees, ledger, points, tenders, wallet

SCHEMA = """
CREATE TABLE IF NOT EXISTS refunds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    shop_order_id INTEGER NOT NULL REFERENCES shop_orders(id),
    reason TEXT NOT NULL,
    cents INTEGER NOT NULL,
    to_points INTEGER NOT NULL,
    to_wallet INTEGER NOT NULL,
    to_card INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS refunds_by_order ON refunds (order_id);
"""

router = APIRouter(prefix="/api/orders/{order_id}/refunds")


def shipping_left(part) -> int:
    return part["shipping_cents"] - part["shipping_refunded_cents"]


def mark_pieces(con, part_id: int, pieces: list[tuple[int | None, int]]) -> None:
    """Write down for which lines the money goes back. None stands for the shipping costs."""
    for line_id, amount in pieces:
        if line_id is None:
            con.execute(
                "UPDATE shop_orders SET shipping_refunded_cents = shipping_refunded_cents + ? "
                "WHERE id = ?",
                (amount, part_id),
            )
        else:
            con.execute(
                "UPDATE order_lines SET refunded_cents = refunded_cents + ? "
                "WHERE id = ? AND shop_order_id = ?",
                (amount, line_id, part_id),
            )


def sources(con, part, amount: int) -> dict[str, int]:
    """Where the money comes from. A shop that has its money already pays, and gets the fee back."""
    if part["released_at"] is None:
        return {f"part:{part['id']}": -amount}
    value = part["total_cents"] - part["refunded_cents"]
    fee_back = fees.fee(part, value) - fees.fee(part, value - amount)
    con.execute(
        "UPDATE shop_orders SET fee_cents = fee_cents - ? WHERE id = ?", (fee_back, part["id"])
    )
    points.change_earned(con, part["buyer_id"], part["order_id"], value, value - amount)
    return {f"shop:{part['shop_id']}": fee_back - amount, "fees": -fee_back}


def pay_back(con, part_id: int, pieces: list[tuple[int | None, int]], reason: str) -> int:
    """Pay back an amount for each of the pieces. Returns the sum."""
    amount = sum(cents_back for _, cents_back in pieces)
    if amount == 0:
        return 0
    part = orders.find_part(con, part_id)
    order = orders.find(con, part["order_id"])
    if part["refunded_cents"] + amount > part["total_cents"]:
        raise conflict("This is more than the buyer paid")
    back = tenders.divide(order, amount)
    ledger.move(
        con,
        f"refund for order {part_id}",
        {
            **sources(con, part, amount),
            "points": back["points"],
            "wallets": back["wallet"],
            "outside:card": back["card"],
        },
    )
    mark_pieces(con, part_id, pieces)
    con.execute(
        "UPDATE shop_orders SET refunded_cents = refunded_cents + ? WHERE id = ?", (amount, part_id)
    )
    con.execute(
        "UPDATE orders SET refunded_cents = refunded_cents + ? WHERE id = ?", (amount, order["id"])
    )
    points.refund(con, order["buyer_id"], order["id"], back["points"])
    wallet.change(con, order["buyer_id"], order["id"], "refunded", back["wallet"])
    if back["card"]:
        cards.refund(con, order["buyer_id"], order["id"], back["card"])
    con.execute(
        "INSERT INTO refunds (order_id, shop_order_id, reason, cents, to_points, to_wallet, "
        "to_card, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            order["id"],
            part_id,
            reason,
            amount,
            back["points"],
            back["wallet"],
            back["card"],
            clock.now(),
        ),
    )
    timeline.add(con, order["id"], f"{cents.show(amount)} was paid back: {reason}", part_id)
    tell(con, order["buyer_id"], f"You get {cents.show(amount)} back for order {order['id']}")
    return amount


def pay_back_part(con, part_id: int, amount: int, reason: str) -> int:
    """An amount for the whole part of a shop, spread over everything that is not paid back yet."""
    part = orders.find_part(con, part_id)
    left = [(line["id"], lines.left(line)) for line in orders.lines_of(con, part_id)]
    left.append((None, shipping_left(part)))
    spread = cents.split(amount, [rest for _, rest in left])
    pieces = [(line_id, share) for (line_id, _), share in zip(left, spread)]
    return pay_back(con, part_id, pieces, reason)


def refund_json(row) -> dict:
    keys = ("id", "reason", "cents", "to_points", "to_wallet", "to_card")
    return {
        **{key: row[key] for key in keys},
        "part_id": row["shop_order_id"],
        "at": clock.iso(row["created_at"]),
    }


@router.get("")
def my_refunds(order_id: Id, db: Db, user: User):
    with db.read() as con:
        orders.find_own(con, order_id, user["id"])
        rows = con.execute(
            "SELECT * FROM refunds WHERE order_id = ? ORDER BY id", (order_id,)
        ).fetchall()
    return [refund_json(row) for row in rows]
