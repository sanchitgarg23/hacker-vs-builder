"""Monthly statements: every movement of money for a shop, and the yearly spending of a buyer."""
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Path

from ..core import clock
from ..core.db import Db
from ..core.fields import Id
from ..money import ledger
from ..people.accounts import User
from ..people.permissions import require_owner

shop_router = APIRouter(prefix="/api/shops/{shop_id}/statements")
buyer_router = APIRouter(prefix="/api/me/spending")

Year = Annotated[int, Path(ge=2000, le=2099)]
Month = Annotated[int, Path(ge=1, le=12)]


def first_second(year: int, month: int = 1) -> int:
    return int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp())


@shop_router.get("/{year}/{month}")
def month_statement(shop_id: Id, year: Year, month: Month, db: Db, user: User):
    start = first_second(year, month)
    end = first_second(year + month // 12, month % 12 + 1)
    account = f"shop:{shop_id}"
    with db.read() as con:
        require_owner(con, user, shop_id)
        opening = ledger.balance(con, account, before=start)
        rows = ledger.entries(con, account, start, end)
    return {
        "opening_cents": opening,
        "entries": [
            {"at": clock.iso(row["created_at"]), "reason": row["reason"], "cents": row["change"]}
            for row in rows
        ],
        "closing_cents": opening + sum(row["change"] for row in rows),
    }


@buyer_router.get("/{year}")
def year_spending(year: Year, db: Db, user: User):
    """What a buyer paid in a year, by the shop. Refunds count for the year of the order."""
    with db.read() as con:
        rows = con.execute(
            "SELECT shops.name AS shop, COUNT(*) AS orders, "
            "SUM(shop_orders.total_cents - shop_orders.refunded_cents) AS cents "
            "FROM shop_orders JOIN orders ON orders.id = order_id "
            "JOIN shops ON shops.id = shop_orders.shop_id "
            "WHERE orders.buyer_id = ? AND orders.paid_at >= ? AND orders.paid_at < ? "
            "GROUP BY shops.id ORDER BY cents DESC, shops.name",
            (user["id"], first_second(year), first_second(year + 1)),
        ).fetchall()
    return {"cents": sum(row["cents"] for row in rows), "shops": [dict(row) for row in rows]}
