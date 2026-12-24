"""Sending the money of a shop to the bank account of its owner."""
import re
from typing import Annotated

from fastapi import APIRouter
from pydantic import AfterValidator, BaseModel

from ..aftersales import disputes
from ..core import audit, cents, clock, idempotency
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import Id, Price, text
from ..delivery import shipments
from ..people.accounts import User
from ..people.permissions import require_owner
from . import ledger

SMALLEST = 100

SCHEMA = """
CREATE TABLE IF NOT EXISTS bank_accounts (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    holder TEXT NOT NULL,
    iban TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    cents INTEGER NOT NULL,
    iban_end TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""

bank_router = APIRouter(prefix="/api/me/bank-account")
router = APIRouter(prefix="/api/shops/{shop_id}/payouts")

def _plain_iban(value: str) -> str:
    plain = value.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}", plain):
        raise ValueError("this is not an IBAN")
    return plain


class BankAccount(BaseModel):
    holder: text(1, 80)
    iban: Annotated[text(15, 50), AfterValidator(_plain_iban)]


class PayoutRequest(BaseModel):
    cents: Price | None = None


def account_json(row) -> dict:
    return {"holder": row["holder"], "iban_end": row["iban"][-4:]}


def available(con, shop_id: int) -> dict:
    balance = ledger.balance(con, f"shop:{shop_id}")
    on_hold = disputes.money_on_hold(con, shop_id)
    return {
        "balance_cents": balance,
        "on_hold_cents": on_hold,
        "available_cents": max(balance - on_hold, 0),
    }


def payout_json(row) -> dict:
    return {
        "id": row["id"],
        "cents": row["cents"],
        "iban_end": row["iban_end"],
        "at": clock.iso(row["created_at"]),
    }


@bank_router.get("")
def show_bank_account(db: Db, user: User):
    with db.read() as con:
        row = con.execute(
            "SELECT * FROM bank_accounts WHERE user_id = ?", (user["id"],)
        ).fetchone()
    return account_json(row) if row else None


@bank_router.put("")
def set_bank_account(body: BankAccount, db: Db, user: User):
    with db.write() as con:
        con.execute(
            "INSERT OR REPLACE INTO bank_accounts (user_id, holder, iban) VALUES (?, ?, ?)",
            (user["id"], body.holder, body.iban),
        )
        row = con.execute(
            "SELECT * FROM bank_accounts WHERE user_id = ?", (user["id"],)
        ).fetchone()
        return account_json(row)


@router.get("")
def show_payouts(shop_id: Id, db: Db, user: User):
    shipments.settle_old(db, shop_id)
    with db.read() as con:
        require_owner(con, user, shop_id)
        rows = con.execute(
            "SELECT * FROM payouts WHERE shop_id = ? ORDER BY id DESC", (shop_id,)
        ).fetchall()
        return {**available(con, shop_id), "payouts": [payout_json(row) for row in rows]}


@router.post("", status_code=201)
def request_payout(
    shop_id: Id, body: PayoutRequest, db: Db, user: User, key: idempotency.Key = None
):
    """Without an amount, everything that is available is sent."""
    shipments.settle_old(db, shop_id)
    action = f"payout:{shop_id}"
    with db.write() as con:
        require_owner(con, user, shop_id)
        done = idempotency.earlier(con, user["id"], action, key, body)
        if done is not None:
            return done
        account = con.execute(
            "SELECT * FROM bank_accounts WHERE user_id = ?", (user["id"],)
        ).fetchone()
        if account is None:
            raise conflict("Add your bank account first")
        most = available(con, shop_id)["available_cents"]
        amount = most if body.cents is None else body.cents
        if amount > most:
            raise conflict(f"Only {cents.show(most)} is available")
        if amount < SMALLEST:
            raise conflict(f"The smallest payout is {cents.show(SMALLEST)}")
        ledger.move(con, "payout", {f"shop:{shop_id}": -amount, "outside:bank": amount})
        payout_id = con.execute(
            "INSERT INTO payouts (shop_id, user_id, cents, iban_end, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (shop_id, user["id"], amount, account["iban"][-4:], clock.now()),
        ).lastrowid
        audit.write(con, shop_id, user["id"], "asked for a payout", cents.show(amount))
        row = con.execute("SELECT * FROM payouts WHERE id = ?", (payout_id,)).fetchone()
        return idempotency.remember(con, user["id"], action, key, body, payout_json(row))
