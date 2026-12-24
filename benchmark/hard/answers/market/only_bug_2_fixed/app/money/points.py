"""Loyalty points. One point is worth one cent.

Buyers earn one point for every full 1.00 they spend, when the goods have arrived. Points for things
that go back are taken away again, even if that leaves less than zero.
"""
from fastapi import APIRouter

from ..core import clock
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import Page
from ..core.paging import paged, window
from ..people.accounts import User

SPENT_FOR_ONE = 100

SCHEMA = """
CREATE TABLE IF NOT EXISTS point_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_id INTEGER REFERENCES orders(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('earned', 'taken_back', 'spent', 'given_back', 'refunded')),
    change INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS point_moves_by_user ON point_moves (user_id, id);
"""

router = APIRouter(prefix="/api/points")


def balance(con, user_id: int) -> int:
    return con.execute(
        "SELECT COALESCE(SUM(change), 0) FROM point_moves WHERE user_id = ?", (user_id,)
    ).fetchone()[0]


def _add(con, user_id: int, order_id: int, kind: str, change: int) -> None:
    if change:
        con.execute(
            "INSERT INTO point_moves (user_id, order_id, kind, change, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, order_id, kind, change, clock.now()),
        )


def held(con, order_id: int) -> int:
    """The points that an order has taken from its buyer."""
    return con.execute(
        "SELECT COALESCE(-SUM(change), 0) FROM point_moves "
        "WHERE order_id = ? AND kind IN ('spent', 'given_back')",
        (order_id,),
    ).fetchone()[0]


def take(con, user_id: int, order_id: int, amount: int) -> None:
    """Use points for an order. It is safe to call this twice."""
    if amount == 0:
        return
    done = con.execute(
        "SELECT 1 FROM point_moves WHERE order_id = ? AND kind = 'spent'", (order_id,)
    ).fetchone()
    if done:
        return
    if amount > balance(con, user_id):
        raise conflict("You do not have so many points")
    _add(con, user_id, order_id, "spent", -amount)


def give_back(con, user_id: int, order_id: int) -> None:
    """The payment did not work."""
    _add(con, user_id, order_id, "given_back", held(con, order_id))


def refund(con, user_id: int, order_id: int, amount: int) -> None:
    _add(con, user_id, order_id, "refunded", amount)


def earned_for(cents: int) -> int:
    return cents // SPENT_FOR_ONE


def change_earned(con, user_id: int, order_id: int, before: int, after: int) -> None:
    """What the buyer spends for good changed, so the points for it change too."""
    change = earned_for(after) - earned_for(before)
    _add(con, user_id, order_id, "earned" if change > 0 else "taken_back", change)


def move_json(row) -> dict:
    return {
        "order_id": row["order_id"],
        "kind": row["kind"],
        "change": row["change"],
        "at": clock.iso(row["created_at"]),
    }


@router.get("")
def my_points(db: Db, user: User, page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM point_moves WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (user["id"], *window(page)),
        ).fetchall()
        return {"balance": balance(con, user["id"]), **paged(rows, page, move_json)}
