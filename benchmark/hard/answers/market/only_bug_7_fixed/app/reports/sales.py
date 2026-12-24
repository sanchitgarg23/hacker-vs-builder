"""What a shop sold in a period."""
from typing import Annotated

from fastapi import APIRouter, Query

from ..core import clock
from ..core.db import Db
from ..core.errors import wrong_input
from ..core.fields import Id, Moment

router = APIRouter(prefix="/api/shops/{shop_id}/reports/sales")

Start = Annotated[Moment | None, Query()]
End = Annotated[Moment | None, Query()]

IN_PERIOD = (
    "FROM shop_orders JOIN orders ON orders.id = order_id "
    "WHERE shop_orders.shop_id = ? AND orders.paid_at >= ? AND orders.paid_at < ?"
)


def period(start: int | None, end: int | None) -> tuple[int, int]:
    """The last 30 days, if the caller gives no dates."""
    last = end if end is not None else clock.now() + 1
    first = start if start is not None else last - 30 * clock.DAY
    if first >= last:
        raise wrong_input("The start must be before the end")
    return first, last


def totals(con, shop_id: int, first: int, last: int) -> dict:
    row = con.execute(
        "SELECT COUNT(*) AS orders, COALESCE(SUM(shop_orders.items_cents), 0) AS items_cents, "
        "COALESCE(SUM(shop_orders.discount_cents), 0) AS discount_cents, "
        "COALESCE(SUM(shop_orders.shipping_cents), 0) AS shipping_cents, "
        "COALESCE(SUM(shop_orders.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(shop_orders.refunded_cents), 0) AS refunded_cents, "
        f"COALESCE(SUM(shop_orders.fee_cents), 0) AS fee_cents {IN_PERIOD}",
        (shop_id, first, last),
    ).fetchone()
    return dict(row)


def by_product(con, shop_id: int, first: int, last: int) -> list[dict]:
    rows = con.execute(
        "SELECT order_lines.sku, order_lines.title, order_lines.variant_name AS variant, "
        "SUM(quantity - cancelled - returned) AS pieces, "
        "SUM(net_cents - order_lines.refunded_cents) AS net_cents "
        "FROM order_lines JOIN shop_orders ON shop_orders.id = shop_order_id "
        "JOIN orders ON orders.id = order_id "
        "WHERE shop_orders.shop_id = ? AND orders.paid_at >= ? AND orders.paid_at < ? "
        "GROUP BY order_lines.variant_id ORDER BY net_cents DESC, order_lines.sku",
        (shop_id, first, last),
    ).fetchall()
    return [dict(row) for row in rows]


@router.get("")
def sales_report(shop_id: Id, db: Db, start: Start = None, end: End = None):
    first, last = period(start, end)
    with db.read() as con:
        return {
            "start": clock.iso(first),
            "end": clock.iso(last),
            **totals(con, shop_id, first, last),
            "products": by_product(con, shop_id, first, last),
        }
