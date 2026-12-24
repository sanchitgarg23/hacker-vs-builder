"""Receipts for customers and the daily takings for the staff."""
from datetime import date

from fastapi import APIRouter, HTTPException

from . import clock, orders, payments, refunds
from .accounts import User
from .db import Db
from .fields import Id
from .permissions import require_staff

router = APIRouter(prefix="/api")


@router.get("/orders/{order_id}/receipt")
def receipt(order_id: Id, db: Db, user: User):
    with db.read() as con:
        order = orders.find_order(con, order_id, user)
        payment = payments.approved(con, order_id)
        if payment is None:
            raise HTTPException(409, "This order has not been paid")
        rows = con.execute("SELECT * FROM refunds WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
        paid_back = refunds.paid_back(con, order_id)
        return {
            "number": f"IP-{order_id:06}",
            "order": orders.order_json(con, order),
            "payment": payments.payment_json(con, payment),
            "refunds": [refunds.refund_json(row) for row in rows],
            "paid_cents": payment["amount_cents"],
            "paid_back_cents": paid_back,
            "kept_cents": payment["amount_cents"] - paid_back,
        }


@router.get("/takings")
def takings(day: date, db: Db, user: User):
    """What came in and what was paid back on one day (UTC)."""
    require_staff(user)
    during = "strftime('%Y-%m-%d', created_at, 'unixepoch') = ?"
    with db.read() as con:
        count, came_in = con.execute(
            f"SELECT COUNT(*), COALESCE(SUM(amount_cents), 0) FROM payments WHERE status = 'approved' AND {during}",
            (day.isoformat(),),
        ).fetchone()
        back = con.execute(
            f"SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE {during}", (day.isoformat(),)
        ).fetchone()[0]
    return {"day": day.isoformat(), "payments": count, "came_in_cents": came_in,
            "paid_back_cents": back, "difference_cents": came_in - back}  # fmt: skip
