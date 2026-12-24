"""The warehouses of a shop. Orders are packed from the active ones, in order of priority."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..core import audit
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Country, Id, text, whole
from ..people.accounts import User

MOST = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS warehouses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    name TEXT NOT NULL,
    country TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1
);
"""

team_router = APIRouter(prefix="/api/shops/{shop_id}/warehouses")
router = APIRouter(prefix="/api/shops/{shop_id}/warehouses")


class NewWarehouse(BaseModel):
    name: text(1, 60)
    country: Country
    priority: whole(1, 100) = 1


class WarehouseChange(BaseModel):
    name: text(1, 60) | None = None
    priority: whole(1, 100) | None = None
    active: bool | None = None


def find(con, shop_id: int, warehouse_id: int):
    row = con.execute(
        "SELECT * FROM warehouses WHERE id = ? AND shop_id = ?", (warehouse_id, shop_id)
    ).fetchone()
    if row is None:
        raise missing("Warehouse")
    return row


def warehouse_json(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "country": row["country"],
        "priority": row["priority"],
        "active": bool(row["active"]),
    }


@team_router.get("")
def list_warehouses(shop_id: Id, db: Db):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM warehouses WHERE shop_id = ? ORDER BY priority, id", (shop_id,)
        ).fetchall()
    return [warehouse_json(row) for row in rows]


@router.post("", status_code=201)
def add_warehouse(shop_id: Id, body: NewWarehouse, db: Db, user: User):
    with db.write() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM warehouses WHERE shop_id = ?", (shop_id,)
        ).fetchone()[0]
        if count >= MOST:
            raise conflict(f"A shop can have at most {MOST} warehouses")
        warehouse_id = con.execute(
            "INSERT INTO warehouses (shop_id, name, country, priority) VALUES (?, ?, ?, ?)",
            (shop_id, body.name, body.country, body.priority),
        ).lastrowid
        audit.write(con, shop_id, user["id"], "added a warehouse", body.name)
        return warehouse_json(find(con, shop_id, warehouse_id))


@router.patch("/{warehouse_id}")
def change_warehouse(shop_id: Id, warehouse_id: Id, body: WarehouseChange, db: Db, user: User):
    with db.write() as con:
        old = find(con, shop_id, warehouse_id)
        new = {**dict(old), **body.model_dump(exclude_none=True)}
        if old["active"] and not new["active"]:
            reserved = con.execute(
                "SELECT COALESCE(SUM(reserved), 0) FROM stock_levels WHERE warehouse_id = ?",
                (warehouse_id,),
            ).fetchone()[0]
            if reserved:
                raise conflict("Some of the stock here is promised to buyers. Send it first")
        con.execute(
            "UPDATE warehouses SET name = ?, priority = ?, active = ? WHERE id = ?",
            (new["name"], new["priority"], int(new["active"]), warehouse_id),
        )
        audit.write(con, shop_id, user["id"], "changed a warehouse", new["name"])
        return warehouse_json(find(con, shop_id, warehouse_id))
