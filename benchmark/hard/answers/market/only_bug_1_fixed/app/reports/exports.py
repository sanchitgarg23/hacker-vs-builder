"""Links to CSV files, for opening a list in a spreadsheet program. They work without logging in."""
import csv
import io
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..core import audit, cents, clock
from ..core.db import Db
from ..core.errors import missing
from ..core.fields import Id
from ..people import security
from ..people.accounts import User
from ..people.permissions import MANAGERS, role_in
from . import sales, stock_list

VALID = 30 * clock.DAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS export_links (
    token_hash TEXT PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api/shops/{shop_id}/exports")
link_router = APIRouter(prefix="/api/exports")


class NewExport(BaseModel):
    kind: Literal["stock", "orders", "products_sold"]


def order_rows(con, shop_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT shop_orders.id, orders.paid_at, users.name AS buyer, shop_orders.status, "
        "shop_orders.total_cents, shop_orders.refunded_cents FROM shop_orders "
        "JOIN orders ON orders.id = order_id JOIN users ON users.id = shop_orders.buyer_id "
        "WHERE shop_id = ? AND orders.paid_at IS NOT NULL ORDER BY shop_orders.id",
        (shop_id,),
    ).fetchall()
    return [
        {
            "order": row["id"],
            "paid": clock.iso(row["paid_at"]),
            "buyer": row["buyer"],
            "status": row["status"],
            "total": cents.show(row["total_cents"]),
            "refunded": cents.show(row["refunded_cents"]),
        }
        for row in rows
    ]


def safe_cell(value) -> str:
    """Spreadsheets run cells that start like a formula, so those get an apostrophe."""
    content = "" if value is None else str(value)
    if isinstance(value, str) and content.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + content
    return content


def to_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    if rows:
        writer.writerow(rows[0])
    for row in rows:
        writer.writerow([safe_cell(value) for value in row.values()])
    return out.getvalue()


@router.post("", status_code=201)
def make_link(shop_id: Id, body: NewExport, db: Db, user: User):
    token = security.new_token()
    with db.write() as con:
        con.execute(
            "INSERT INTO export_links (token_hash, shop_id, user_id, kind, expires_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (security.hash_token(token), shop_id, user["id"], body.kind, clock.now() + VALID),
        )
        audit.write(con, shop_id, user["id"], "made an export link", body.kind)
    return {"url": f"/api/exports/{token}"}


@link_router.get("/{token}", response_class=PlainTextResponse)
def download(token: str, db: Db):
    """The list as it is now. The person who made the link must still be allowed to see it."""
    with db.read() as con:
        link = con.execute(
            "SELECT * FROM export_links WHERE token_hash = ? AND expires_at > ?",
            (security.hash_token(token), clock.now()),
        ).fetchone()
        if link is None or role_in(con, link["shop_id"], link["user_id"]) not in MANAGERS:
            raise missing("Export")
        if link["kind"] == "stock":
            rows = stock_list.rows(con, link["shop_id"])
        elif link["kind"] == "orders":
            rows = order_rows(con, link["shop_id"])
        else:
            rows = sales.by_product(con, link["shop_id"], 0, clock.now() + 1)
    return PlainTextResponse(to_csv(rows), media_type="text/csv")
