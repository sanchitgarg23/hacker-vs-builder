"""The simulated card company. No real money moves, and no card numbers are used.

`card-ok` is always accepted and `card-declined` never. Every attempt is written down.
"""
from typing import Literal

from ..core import clock

Card = Literal["card-ok", "card-declined"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS card_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_id INTEGER REFERENCES orders(id),
    kind TEXT NOT NULL CHECK (kind IN ('charged', 'declined', 'refunded')),
    cents INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
"""


def _record(con, user_id: int, order_id: int | None, kind: str, cents: int) -> None:
    con.execute(
        "INSERT INTO card_records (user_id, order_id, kind, cents, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, order_id, kind, cents, clock.now()),
    )


def charge(con, user_id: int, order_id: int | None, cents: int, card: str) -> bool:
    """Ask for the money. The answer is no if the card is declined."""
    approved = card == "card-ok"
    _record(con, user_id, order_id, "charged" if approved else "declined", cents)
    return approved


def refund(con, user_id: int, order_id: int, cents: int) -> None:
    _record(con, user_id, order_id, "refunded", cents)
