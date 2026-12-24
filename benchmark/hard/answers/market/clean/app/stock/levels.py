"""How many pieces of a variant are in each warehouse, and how many are promised to buyers."""
from fastapi import APIRouter

from ..catalog import variants
from ..core.db import Db
from ..core.fields import Id

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_levels (
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
    on_hand INTEGER NOT NULL DEFAULT 0 CHECK (on_hand >= 0),
    reserved INTEGER NOT NULL DEFAULT 0 CHECK (reserved >= 0),
    PRIMARY KEY (variant_id, warehouse_id),
    CHECK (reserved <= on_hand)
);
"""

router = APIRouter(prefix="/api/shops/{shop_id}/variants/{variant_id}/stock")


def available(con, variant_id: int) -> int:
    """The number of pieces that can still be sold."""
    return con.execute(
        "SELECT COALESCE(SUM(on_hand - reserved), 0) FROM stock_levels "
        "JOIN warehouses ON warehouses.id = warehouse_id AND warehouses.active = 1 "
        "WHERE variant_id = ?",
        (variant_id,),
    ).fetchone()[0]


def level(con, variant_id: int, warehouse_id: int):
    """The numbers for one warehouse. The row is made when it is needed for the first time."""
    con.execute(
        "INSERT OR IGNORE INTO stock_levels (variant_id, warehouse_id) VALUES (?, ?)",
        (variant_id, warehouse_id),
    )
    return con.execute(
        "SELECT * FROM stock_levels WHERE variant_id = ? AND warehouse_id = ?",
        (variant_id, warehouse_id),
    ).fetchone()


def by_warehouse(con, variant_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT warehouse_id, warehouses.name, on_hand, reserved FROM stock_levels "
        "JOIN warehouses ON warehouses.id = warehouse_id WHERE variant_id = ? "
        "ORDER BY priority, warehouse_id",
        (variant_id,),
    ).fetchall()
    return [dict(row) for row in rows]


@router.get("")
def show_stock(shop_id: Id, variant_id: Id, db: Db):
    with db.read() as con:
        variants.find(con, shop_id, variant_id)
        return by_warehouse(con, variant_id)
