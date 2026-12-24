"""For the people who run the marketplace: shops, commissions and the books."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..core.db import Db, like
from ..core.fields import Id, Page, Search, whole
from ..core.paging import paged, window
from ..people.notifications import tell_shop
from ..people.permissions import find_shop

router = APIRouter(prefix="/api/admin")


class ShopRules(BaseModel):
    suspended: bool | None = None
    commission_bp: whole(0, 5000) | None = None


def shop_json(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "status": row["status"],
        "suspended": bool(row["suspended"]),
        "commission_bp": row["commission_bp"],
    }


@router.get("/shops")
def list_shops(db: Db, q: Search = "", page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM shops WHERE casefold(name) LIKE ? ESCAPE '!' "
            "ORDER BY id LIMIT ? OFFSET ?",
            (like(q), *window(page)),
        ).fetchall()
    return paged(rows, page, shop_json)


@router.patch("/shops/{shop_id}")
def change_rules(shop_id: Id, body: ShopRules, db: Db):
    """A new commission counts for new orders only."""
    with db.write() as con:
        shop = find_shop(con, shop_id)
        new = {**dict(shop), **body.model_dump(exclude_none=True)}
        con.execute(
            "UPDATE shops SET suspended = ?, commission_bp = ? WHERE id = ?",
            (int(new["suspended"]), new["commission_bp"], shop_id),
        )
        if bool(shop["suspended"]) != bool(new["suspended"]):
            change = "suspended" if new["suspended"] else "allowed to sell again"
            tell_shop(con, shop_id, f"{shop['name']} was {change} by the marketplace")
        return shop_json(find_shop(con, shop_id))


def books(con) -> list[dict]:
    """Compares the ledger with what the other tables say."""
    number = lambda sql: con.execute(sql).fetchone()[0]
    ledger_sum = "SELECT COALESCE(SUM(change), 0) FROM ledger WHERE account "
    checks = [
        ("all accounts together", number("SELECT COALESCE(SUM(change), 0) FROM ledger"), 0),
        (
            "money for orders on the way",
            number(ledger_sum + "LIKE 'part:%'"),
            number(
                "SELECT COALESCE(SUM(total_cents - refunded_cents), 0) FROM shop_orders "
                "WHERE status != 'unpaid' AND released_at IS NULL"
            ),
        ),
        (
            "wallets",
            number(ledger_sum + "= 'wallets'"),
            number("SELECT COALESCE(SUM(balance_cents), 0) FROM wallets"),
        ),
        (
            "gift cards",
            number(ledger_sum + "= 'gift_cards'"),
            number("SELECT COALESCE(SUM(cents), 0) FROM gift_cards WHERE claimed_by IS NULL"),
        ),
        (
            "fees",
            number(ledger_sum + "= 'fees'"),
            number("SELECT COALESCE(SUM(fee_cents), 0) FROM shop_orders"),
        ),
    ]
    return [
        {"what": what, "ledger_cents": have, "expected_cents": want, "right": have == want}
        for what, have, want in checks
    ]


@router.get("/overview")
def overview(db: Db):
    with db.read() as con:
        count = lambda table: con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        return {
            "people": count("users"),
            "shops": count("shops"),
            "paid_orders": count("orders WHERE status = 'paid'"),
            "open_disputes": count("disputes WHERE status != 'closed'"),
            "books": books(con),
        }
