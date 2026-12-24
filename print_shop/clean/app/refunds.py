"""Paying money back, always to the card that paid."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import bank, clock, orders, payments, repeats
from .accounts import User
from .db import Db
from .fields import Id, text, whole
from .permissions import require_staff

SCHEMA = """
CREATE TABLE IF NOT EXISTS refunds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    payment_id INTEGER NOT NULL REFERENCES payments(id),
    amount_cents INTEGER NOT NULL,
    reason TEXT NOT NULL,
    made_by INTEGER NOT NULL REFERENCES users(id),
    bank_reference TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Refund(BaseModel):
    amount_cents: whole(1, 2**53)
    reason: text(3, 300)


def refund_json(refund) -> dict:
    return {
        "id": refund["id"],
        "order_id": refund["order_id"],
        "amount_cents": refund["amount_cents"],
        "reason": refund["reason"],
        "created_at": clock.iso(refund["created_at"]),
    }


def paid_back(con, order_id: int) -> int:
    return con.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE order_id = ?", (order_id,)
    ).fetchone()[0]


def pay_back(con, payment, amount_cents: int, user: dict, reason: str):
    """Send money back and write it down."""
    if amount_cents > payment["amount_cents"] - paid_back(con, payment["order_id"]):
        raise HTTPException(409, "This is more than what is left of the payment")
    reference = bank.pay_back(con, payment["card_token"], amount_cents)
    refund_id = con.execute(
        "INSERT INTO refunds (order_id, payment_id, amount_cents, reason, made_by, bank_reference, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (payment["order_id"], payment["id"], amount_cents, reason, user["id"], reference, clock.now()),
    ).lastrowid
    return con.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()


def pay_back_rest(con, order_id: int, user: dict, reason: str) -> None:
    """Send back everything that has not been sent back yet."""
    payment = payments.approved(con, order_id)
    if payment:
        rest = payment["amount_cents"] - paid_back(con, order_id)
        if rest:
            pay_back(con, payment, rest, user, reason)


@router.post("/orders/{order_id}/refunds", status_code=201)
def refund(order_id: Id, body: Refund, db: Db, user: User, key: repeats.Key = None):
    require_staff(user)
    request = {"refund": order_id, **body.model_dump()}
    with db.write() as con:
        earlier = repeats.earlier_answer(con, user, key, request)
        if earlier:
            return JSONResponse(earlier[1], earlier[0])
        orders.require_status(orders.find_order(con, order_id, user), "sent")
        made = pay_back(con, payments.approved(con, order_id), body.amount_cents, user, body.reason)
        answer = refund_json(made)
        repeats.remember(con, user, key, request, 201, answer)
    return JSONResponse(answer, 201)
