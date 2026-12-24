"""Orders that are not paid in time are closed, so that others can buy the goods."""
from ..core import clock
from ..core.db import Database
from ..stock import reservations
from . import coupons, timeline

TIME_TO_PAY = 30 * clock.MINUTE


def close_unpaid(con, order_id: int, status: str) -> None:
    """Let go of everything that an unpaid order holds."""
    lines = con.execute(
        "SELECT order_lines.id FROM order_lines "
        "JOIN shop_orders ON shop_orders.id = shop_order_id WHERE order_id = ?",
        (order_id,),
    ).fetchall()
    for line in lines:
        reservations.release(con, line["id"])
    coupons.give_back(con, order_id)
    con.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    timeline.add(con, order_id, f"The order was {status}")


def overdue(con) -> list[int]:
    rows = con.execute(
        "SELECT id FROM orders WHERE status = 'unpaid' AND expires_at <= ? ORDER BY id",
        (clock.now(),),
    ).fetchall()
    return [row["id"] for row in rows]


def close_overdue(con) -> None:
    for order_id in overdue(con):
        close_unpaid(con, order_id, "expired")


def tidy(db: Database) -> None:
    """For requests that show what is available. It writes only if there is something to do."""
    with db.read() as con:
        found = overdue(con)
    if found:
        with db.write() as con:
            close_overdue(con)
