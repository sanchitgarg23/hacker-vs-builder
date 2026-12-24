"""The commission of the marketplace, and handing the rest to the shop."""
from ..core import cents, clock
from . import ledger, points


def fee(part, value: int) -> int:
    """The commission for what the buyer finally pays for one shop's part."""
    return cents.percent(value, part["commission_bp"])


def release(con, part) -> None:
    """Everything has arrived: the shop gets its money, the buyer gets points."""
    value = part["total_cents"] - part["refunded_cents"]
    commission = fee(part, value)
    ledger.move(
        con,
        f"order {part['id']} delivered",
        {
            f"part:{part['id']}": -value,
            f"shop:{part['shop_id']}": value - commission,
            "fees": commission,
        },
    )
    con.execute(
        "UPDATE shop_orders SET fee_cents = ?, released_at = ? WHERE id = ?",
        (commission, clock.now(), part["id"]),
    )
    points.change_earned(con, part["buyer_id"], part["order_id"], 0, value)
