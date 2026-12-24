"""Paying for an order with a simulated card."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from . import bank, cards, clock, orders, repeats
from .accounts import User
from .db import Db
from .fields import BodyId, Id, whole

SCHEMA = """
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    status TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    card_token TEXT NOT NULL REFERENCES bank_cards(token),
    bank_reference TEXT,
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Card(BaseModel):
    number: str = Field(max_length=40, repr=False)
    expiry_month: whole(1, 12)
    expiry_year: whole(2000, 2100)
    security_code: str = Field(pattern=r"^[0-9]{3,4}$", repr=False)


class Payment(BaseModel):
    total_cents: whole(1, 2**53)
    card: Card | None = None
    saved_card_id: BodyId | None = None
    save_card: bool = False

    @model_validator(mode="after")
    def one_card(self):
        if (self.card is None) == (self.saved_card_id is None):
            raise ValueError("give a new card or a saved card")
        return self


def payment_json(con, payment) -> dict:
    card = bank.find_card(con, payment["card_token"])
    return {
        "id": payment["id"],
        "order_id": payment["order_id"],
        "status": payment["status"],
        "amount_cents": payment["amount_cents"],
        "card": f"{card['brand']} ending in {card['last4']}",
        "created_at": clock.iso(payment["created_at"]),
    }


def approved(con, order_id: int):
    """The payment that paid the order. There is never more than one."""
    return con.execute(
        "SELECT * FROM payments WHERE order_id = ? AND status = 'approved'", (order_id,)
    ).fetchone()


@router.post("/orders/{order_id}/pay", status_code=201)
def pay(order_id: Id, body: Payment, db: Db, user: User, key: repeats.Key = None):
    # The security code and the full card number must not be kept, not even to recognise a request.
    request = {"pay": order_id, "total_cents": body.total_cents, "saved_card_id": body.saved_card_id,
               "last4": body.card.number[-4:] if body.card else None, "save_card": body.save_card}  # fmt: skip
    with db.write() as con:
        earlier = repeats.earlier_answer(con, user, key, request)
        if earlier:
            return JSONResponse(earlier[1], earlier[0])
        order = orders.find_own(con, order_id, user)
        orders.require_status(order, "unpaid")
        if body.total_cents != order["total_cents"]:
            raise HTTPException(409, "The order has changed. Please look at the new total.")
        if body.card:
            token = bank.register(con, body.card)
        else:
            token = cards.find_own(con, body.saved_card_id, user)["bank_token"]
        reference = bank.charge(con, token, order["total_cents"])
        payment_id = con.execute(
            "INSERT INTO payments (order_id, status, amount_cents, card_token, bank_reference, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (order_id, "approved" if reference else "declined", order["total_cents"], token, reference, clock.now()),
        ).lastrowid
        if reference:
            orders.set_status(con, order_id, "paid")
            if body.card and body.save_card:
                cards.save(con, user, token)
            payment = con.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
            status, answer = 201, payment_json(con, payment)
        else:
            # Not an exception, because the declined payment must stay on record.
            status, answer = 402, {"detail": "The bank declined this card"}
        repeats.remember(con, user, key, request, status, answer)
    return JSONResponse(answer, status)


@router.get("/orders/{order_id}/payments")
def payments_of_order(order_id: Id, db: Db, user: User):
    with db.read() as con:
        orders.find_order(con, order_id, user)
        rows = con.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
        return [payment_json(con, row) for row in rows]
