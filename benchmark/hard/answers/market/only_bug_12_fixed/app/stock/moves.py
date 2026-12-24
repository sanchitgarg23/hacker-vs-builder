"""Everything that goes into or out of a warehouse, as a list that is never changed."""
from fastapi import APIRouter

from ..catalog import variants
from ..core import clock
from ..core.db import Db
from ..core.fields import Id, Page
from ..core.paging import paged, window
from . import levels

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
    change INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS moves_by_variant ON stock_moves (variant_id, id);
"""

router = APIRouter(prefix="/api/shops/{shop_id}/variants/{variant_id}/moves")


def move(con, variant_id: int, warehouse_id: int, change: int, reason: str) -> None:
    """Change the number of pieces on hand and write down why."""
    levels.level(con, variant_id, warehouse_id)
    con.execute(
        "UPDATE stock_levels SET on_hand = on_hand + ? WHERE variant_id = ? AND warehouse_id = ?",
        (change, variant_id, warehouse_id),
    )
    con.execute(
        "INSERT INTO stock_moves (variant_id, warehouse_id, change, reason, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (variant_id, warehouse_id, change, reason, clock.now()),
    )


def move_json(row) -> dict:
    return {
        "warehouse_id": row["warehouse_id"],
        "change": row["change"],
        "reason": row["reason"],
        "at": clock.iso(row["created_at"]),
    }


@router.get("")
def list_moves(shop_id: Id, variant_id: Id, db: Db, page: Page = 1):
    with db.read() as con:
        variants.find(con, shop_id, variant_id)
        rows = con.execute(
            "SELECT * FROM stock_moves WHERE variant_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (variant_id, *window(page)),
        ).fetchall()
    return paged(rows, page, move_json)
