"""The wallet of a buyer. It is filled with gift cards and pays for orders."""
from fastapi import APIRouter

from ..core import clock
from ..core.db import Db
from ..core.fields import Page
from ..core.paging import paged, window
from ..people.accounts import User

SCHEMA = """
CREATE TABLE IF NOT EXISTS wallets (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    balance_cents INTEGER NOT NULL DEFAULT 0 CHECK (balance_cents >= 0)
);
CREATE TABLE IF NOT EXISTS wallet_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_id INTEGER REFERENCES orders(id),
    kind TEXT NOT NULL CHECK (kind IN ('gift_card', 'paid', 'given_back', 'refunded')),
    change INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS wallet_moves_by_user ON wallet_moves (user_id, id);
"""

router = APIRouter(prefix="/api/wallet")


def balance(con, user_id: int) -> int:
    row = con.execute(
        "SELECT balance_cents FROM wallets WHERE user_id = ?", (user_id,)
    ).fetchone()
    return row["balance_cents"] if row else 0


def change(con, user_id: int, order_id: int | None, kind: str, cents: int) -> None:
    if cents == 0:
        return
    con.execute("INSERT OR IGNORE INTO wallets (user_id) VALUES (?)", (user_id,))
    con.execute(
        "UPDATE wallets SET balance_cents = balance_cents + ? WHERE user_id = ?", (cents, user_id)
    )
    con.execute(
        "INSERT INTO wallet_moves (user_id, order_id, kind, change, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, order_id, kind, cents, clock.now()),
    )


def paid_for(con, order_id: int) -> int:
    """What the wallet has paid for an order and did not get back after a failed payment."""
    return con.execute(
        "SELECT COALESCE(-SUM(change), 0) FROM wallet_moves "
        "WHERE order_id = ? AND kind IN ('paid', 'given_back')",
        (order_id,),
    ).fetchone()[0]


def take(con, user_id: int, order_id: int, cents: int) -> None:
    """Pay for an order. It is safe to call this twice."""
    if paid_for(con, order_id) == 0:
        change(con, user_id, order_id, "paid", -cents)


def give_back(con, user_id: int, order_id: int) -> None:
    """The payment did not work."""
    change(con, user_id, order_id, "given_back", paid_for(con, order_id))


def move_json(row) -> dict:
    return {
        "order_id": row["order_id"],
        "kind": row["kind"],
        "change_cents": row["change"],
        "at": clock.iso(row["created_at"]),
    }


@router.get("")
def my_wallet(db: Db, user: User, page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM wallet_moves WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (user["id"], *window(page)),
        ).fetchall()
        return {"balance_cents": balance(con, user["id"]), **paged(rows, page, move_json)}
