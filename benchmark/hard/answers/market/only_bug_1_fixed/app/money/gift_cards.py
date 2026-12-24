"""Gift cards. The buyer gets a code once and gives it to somebody, who puts it into a wallet."""
import hashlib
import secrets

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..core import cents, clock, idempotency
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import text, whole
from ..people.accounts import User
from ..people.notifications import tell
from . import cards, ledger, wallet

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 16

SCHEMA = """
CREATE TABLE IF NOT EXISTS gift_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code_hash TEXT NOT NULL UNIQUE,
    cents INTEGER NOT NULL,
    buyer_id INTEGER NOT NULL REFERENCES users(id),
    claimed_by INTEGER REFERENCES users(id),
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api/gift-cards")


class NewGiftCard(BaseModel):
    cents: whole(500, 50_000)
    card: cards.Card


class Claim(BaseModel):
    code: text(1, 40)


def hash_code(code: str) -> str:
    plain = "".join(letter for letter in code.upper() if letter in LETTERS)
    return hashlib.sha256(plain.encode()).hexdigest()


def new_code() -> str:
    letters = "".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH))
    return "-".join(letters[i : i + 4] for i in range(0, CODE_LENGTH, 4))


@router.get("")
def my_gift_cards(db: Db, user: User):
    """The cards this person bought. The codes are not kept, so they are not shown again."""
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM gift_cards WHERE buyer_id = ? ORDER BY id DESC", (user["id"],)
        ).fetchall()
    return [
        {
            "id": row["id"],
            "cents": row["cents"],
            "used": row["claimed_by"] is not None,
            "bought_at": clock.iso(row["created_at"]),
        }
        for row in rows
    ]


@router.post("", status_code=201)
def buy_gift_card(body: NewGiftCard, db: Db, user: User, key: idempotency.Key = None):
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], "gift-card", key, body)
        if done is not None:
            return done
        approved = cards.charge(con, user["id"], None, body.cents, body.card)
        if approved:
            code = new_code()
            card_id = con.execute(
                "INSERT INTO gift_cards (code_hash, cents, buyer_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                (hash_code(code), body.cents, user["id"], clock.now()),
            ).lastrowid
            ledger.move(con, "gift card", {"outside:card": -body.cents, "gift_cards": body.cents})
            answer = {"id": card_id, "cents": body.cents, "code": code}
            return idempotency.remember(con, user["id"], "gift-card", key, body, answer)
    raise HTTPException(402, "The card was declined")


@router.post("/claim")
def claim(body: Claim, db: Db, user: User):
    """Put the money of a gift card into the wallet. A code works once."""
    with db.write() as con:
        card = con.execute(
            "SELECT * FROM gift_cards WHERE code_hash = ? AND claimed_by IS NULL",
            (hash_code(body.code),),
        ).fetchone()
        if card is None:
            raise conflict("This code is wrong or was used already")
        con.execute("UPDATE gift_cards SET claimed_by = ? WHERE id = ?", (user["id"], card["id"]))
        wallet.change(con, user["id"], None, "gift_card", card["cents"])
        ledger.move(con, "gift card used", {"gift_cards": -card["cents"], "wallets": card["cents"]})
        if card["buyer_id"] != user["id"]:
            tell(con, card["buyer_id"], f"Your gift card of {cents.show(card['cents'])} was used")
        return {"added_cents": card["cents"], "balance_cents": wallet.balance(con, user["id"])}
