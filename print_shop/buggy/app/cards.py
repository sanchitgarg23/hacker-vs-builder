"""Cards that customers saved. The shop keeps the bank's token and what is printed on a receipt."""
from fastapi import APIRouter, HTTPException, Response

from . import bank, clock
from .accounts import User
from .db import Db
from .fields import Id

SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    bank_token TEXT NOT NULL UNIQUE REFERENCES bank_cards(token),
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


def card_json(con, saved) -> dict:
    card = bank.find_card(con, saved["bank_token"])
    return {"id": saved["id"], **{key: card[key] for key in ("brand", "last4", "expiry_month", "expiry_year")}}


def find_own(con, card_id: int, user: dict):
    saved = con.execute(
        "SELECT * FROM saved_cards WHERE id = ? AND user_id = ?", (card_id, user["id"])
    ).fetchone()
    if saved is None:
        raise HTTPException(404, "Card not found")
    return saved


def save(con, user: dict, bank_token: str) -> None:
    """Remember a card. The same card is not listed twice."""
    card = bank.find_card(con, bank_token)
    same = con.execute(
        "SELECT saved_cards.id FROM saved_cards JOIN bank_cards ON token = bank_token "
        "WHERE user_id = ? AND brand = ? AND last4 = ? AND expiry_month = ? AND expiry_year = ?",
        (user["id"], card["brand"], card["last4"], card["expiry_month"], card["expiry_year"]),
    ).fetchone()
    if same is None:
        con.execute(
            "INSERT INTO saved_cards (user_id, bank_token, created_at) VALUES (?, ?, ?)",
            (user["id"], bank_token, clock.now()),
        )


@router.get("/cards")
def my_cards(db: Db, user: User):
    with db.read() as con:
        rows = con.execute("SELECT * FROM saved_cards WHERE user_id = ? ORDER BY id", (user["id"],)).fetchall()
        return [card_json(con, row) for row in rows]


@router.delete("/cards/{card_id}", status_code=204)
def remove(card_id: Id, db: Db, user: User):
    with db.write() as con:
        find_own(con, card_id, user)
        con.execute("DELETE FROM saved_cards WHERE id = ?", (card_id,))
    return Response(status_code=204)
