"""A diary for every shop: who changed what, and when."""
from fastapi import APIRouter

from . import clock
from .db import Db
from .fields import Id, Page
from .paging import paged, window

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_by_shop ON audit (shop_id, id);
"""

router = APIRouter(prefix="/api/shops/{shop_id}/diary")


def write(con, shop_id: int, user_id: int, action: str, details: str = "") -> None:
    con.execute(
        "INSERT INTO audit (shop_id, user_id, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
        (shop_id, user_id, action, details, clock.now()),
    )


def entry_json(row) -> dict:
    return {
        "who": row["name"],
        "action": row["action"],
        "details": row["details"],
        "at": clock.iso(row["created_at"]),
    }


@router.get("")
def read_diary(shop_id: Id, db: Db, page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT audit.*, users.name FROM audit JOIN users ON users.id = audit.user_id "
            "WHERE shop_id = ? ORDER BY audit.id DESC LIMIT ? OFFSET ?",
            (shop_id, *window(page)),
        ).fetchall()
    return paged(rows, page, entry_json)
