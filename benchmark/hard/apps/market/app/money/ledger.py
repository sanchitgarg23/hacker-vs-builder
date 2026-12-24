"""The books of the marketplace. Every movement of money is a set of changes that adds up to zero.

Accounts:
    outside:card, outside:bank   money that came in or went out
    part:ID                      paid for one shop's part of an order, not released yet
    shop:ID                      money of a shop
    fees, points                 what the marketplace earns, and what it pays for points
    gift_cards, wallets          money of buyers that is kept here
"""
from ..core import clock

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    movement INTEGER NOT NULL,
    account TEXT NOT NULL,
    change INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ledger_by_account ON ledger (account, id);
"""


def move(con, reason: str, changes: dict[str, int]) -> None:
    if sum(changes.values()) != 0:
        raise RuntimeError(f"These changes do not add up to zero: {changes}")
    movement = con.execute("SELECT COALESCE(MAX(movement), 0) + 1 FROM ledger").fetchone()[0]
    for account, change in changes.items():
        if change:
            con.execute(
                "INSERT INTO ledger (movement, account, change, reason, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (movement, account, change, reason, clock.now()),
            )


def balance(con, account: str, before: int | None = None) -> int:
    return con.execute(
        "SELECT COALESCE(SUM(change), 0) FROM ledger "
        "WHERE account = ? AND (? IS NULL OR created_at < ?)",
        (account, before, before),
    ).fetchone()[0]


def entries(con, account: str, start: int, end: int):
    return con.execute(
        "SELECT * FROM ledger WHERE account = ? AND created_at >= ? AND created_at < ? ORDER BY id",
        (account, start, end),
    ).fetchall()
