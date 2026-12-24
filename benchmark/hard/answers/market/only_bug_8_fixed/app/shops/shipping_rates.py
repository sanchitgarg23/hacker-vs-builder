"""What a shop asks for sending goods to a country."""
from fastapi import APIRouter, Response
from pydantic import BaseModel

from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Cents, Country, Id

SCHEMA = """
CREATE TABLE IF NOT EXISTS shipping_rates (
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    country TEXT NOT NULL,
    base_cents INTEGER NOT NULL,
    per_kilo_cents INTEGER NOT NULL,
    free_from_cents INTEGER,
    PRIMARY KEY (shop_id, country)
);
"""

team_router = APIRouter(prefix="/api/shops/{shop_id}/shipping-rates")
public_router = APIRouter(prefix="/api/shops/{shop_id}/shipping")


class Rate(BaseModel):
    base_cents: Cents
    per_kilo_cents: Cents = 0
    free_from_cents: Cents | None = None


def cost(con, shop_id: int, country: str, grams: int, goods_cents: int) -> int:
    """The price for one shop's part of an order. Every started kilo counts."""
    rate = con.execute(
        "SELECT * FROM shipping_rates WHERE shop_id = ? AND country = ?", (shop_id, country)
    ).fetchone()
    if rate is None:
        name = con.execute("SELECT name FROM shops WHERE id = ?", (shop_id,)).fetchone()["name"]
        raise conflict(f"{name} does not send goods to {country}")
    if rate["free_from_cents"] is not None and goods_cents >= rate["free_from_cents"]:
        return 0
    kilos = (grams + 999) // 1000
    return rate["base_cents"] + kilos * rate["per_kilo_cents"]


def list_rates(con, shop_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT country, base_cents, per_kilo_cents, free_from_cents FROM shipping_rates "
        "WHERE shop_id = ? ORDER BY country",
        (shop_id,),
    ).fetchall()
    return [dict(row) for row in rows]


@public_router.get("")
def show_rates(shop_id: Id, db: Db):
    with db.read() as con:
        return list_rates(con, shop_id)


@team_router.put("/{country}")
def set_rate(shop_id: Id, country: Country, body: Rate, db: Db):
    with db.write() as con:
        con.execute(
            "INSERT OR REPLACE INTO shipping_rates "
            "(shop_id, country, base_cents, per_kilo_cents, free_from_cents) "
            "VALUES (?, ?, ?, ?, ?)",
            (shop_id, country, body.base_cents, body.per_kilo_cents, body.free_from_cents),
        )
        return list_rates(con, shop_id)


@team_router.delete("/{country}", status_code=204)
def remove_rate(shop_id: Id, country: Country, db: Db):
    with db.write() as con:
        changed = con.execute(
            "DELETE FROM shipping_rates WHERE shop_id = ? AND country = ?", (shop_id, country)
        ).rowcount
        if not changed:
            raise missing("Shipping rate")
    return Response(status_code=204)
