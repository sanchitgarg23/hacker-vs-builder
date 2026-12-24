"""Keeps the status of one shop's part of an order up to date, and ends it when all has arrived."""
from ..buying import orders, timeline
from ..money import fees


def status_of(con, part_id: int) -> str:
    row = con.execute(
        "SELECT SUM(quantity - cancelled) AS wanted, SUM(shipped) AS shipped FROM order_lines "
        "WHERE shop_order_id = ?",
        (part_id,),
    ).fetchone()
    on_the_way = con.execute(
        "SELECT COUNT(*) FROM shipments WHERE shop_order_id = ? AND delivered_at IS NULL",
        (part_id,),
    ).fetchone()[0]
    if row["wanted"] == 0:
        return "cancelled"
    if row["shipped"] == 0:
        return "new"
    if row["shipped"] < row["wanted"]:
        return "partly_sent"
    return "sent" if on_the_way else "delivered"


def refresh(con, part_id: int) -> None:
    """Call this after every parcel, delivery and cancellation."""
    part = orders.find_part(con, part_id)
    status = status_of(con, part_id)
    if status == part["status"]:
        return
    con.execute("UPDATE shop_orders SET status = ? WHERE id = ?", (status, part_id))
    if status == "delivered" and part["released_at"] is None:
        timeline.add(con, part["order_id"], "Everything has arrived", part_id)
        fees.release(con, part)
