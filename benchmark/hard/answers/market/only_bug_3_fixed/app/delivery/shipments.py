"""Parcels. A shop can send its part of an order in several parcels."""
from fastapi import APIRouter
from pydantic import BaseModel, Field
from typing import Annotated

from ..buying import lines, orders, timeline
from ..core import clock, idempotency
from ..core.db import Database, Db
from ..core.errors import conflict, missing
from ..core.fields import BodyId, Id, Quantity, text
from ..people.accounts import User
from ..people.notifications import tell
from ..stock import reservations
from . import fulfilment

SURELY_THERE = 14 * clock.DAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS shipments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_order_id INTEGER NOT NULL REFERENCES shop_orders(id),
    carrier TEXT NOT NULL,
    tracking TEXT NOT NULL,
    sent_at INTEGER NOT NULL,
    delivered_at INTEGER
);
CREATE INDEX IF NOT EXISTS shipments_by_part ON shipments (shop_order_id);
CREATE INDEX IF NOT EXISTS shipments_on_the_way ON shipments (sent_at) WHERE delivered_at IS NULL;
CREATE TABLE IF NOT EXISTS shipment_lines (
    shipment_id INTEGER NOT NULL REFERENCES shipments(id),
    line_id INTEGER NOT NULL REFERENCES order_lines(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (shipment_id, line_id)
);
"""

shop_router = APIRouter(prefix="/api/shops/{shop_id}/orders/{part_id}/shipments")
buyer_router = APIRouter(prefix="/api")


class PackedLine(BaseModel):
    line_id: BodyId
    quantity: Quantity


class Parcel(BaseModel):
    lines: Annotated[list[PackedLine], Field(min_length=1, max_length=50)]
    carrier: text(1, 60) = "Post"
    tracking: text(0, 80) = ""


def shipment_json(con, row) -> dict:
    packed = con.execute(
        "SELECT line_id, shipment_lines.quantity, title, variant_name FROM shipment_lines "
        "JOIN order_lines ON order_lines.id = line_id WHERE shipment_id = ? ORDER BY line_id",
        (row["id"],),
    ).fetchall()
    return {
        "id": row["id"],
        "part_id": row["shop_order_id"],
        "carrier": row["carrier"],
        "tracking": row["tracking"],
        "sent_at": clock.iso(row["sent_at"]),
        "delivered_at": clock.iso(row["delivered_at"]),
        "lines": [dict(line) for line in packed],
    }


def of_part(con, part_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT * FROM shipments WHERE shop_order_id = ? ORDER BY id", (part_id,)
    ).fetchall()
    return [shipment_json(con, row) for row in rows]


def find(con, shipment_id: int):
    return con.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()


def delivered_pieces(con, line_id: int) -> int:
    """How many pieces of an order line have arrived."""
    return con.execute(
        "SELECT COALESCE(SUM(quantity), 0) FROM shipment_lines "
        "JOIN shipments ON shipments.id = shipment_id "
        "WHERE line_id = ? AND delivered_at IS NOT NULL",
        (line_id,),
    ).fetchone()[0]


def arrived(con, shipment) -> None:
    now = clock.now()
    con.execute("UPDATE shipments SET delivered_at = ? WHERE id = ?", (now, shipment["id"]))
    con.execute(
        "UPDATE shop_orders SET delivered_at = COALESCE(delivered_at, ?) WHERE id = ?",
        (now, shipment["shop_order_id"]),
    )
    part = orders.find_part(con, shipment["shop_order_id"])
    timeline.add(con, part["order_id"], "A parcel has arrived", part["id"])
    fulfilment.refresh(con, part["id"])


def surely_there(con):
    return con.execute(
        "SELECT * FROM shipments WHERE delivered_at IS NULL AND sent_at <= ? ORDER BY id",
        (clock.now() - SURELY_THERE,),
    ).fetchall()


def settle_old(db: Database) -> None:
    """Some buyers never say that a parcel has arrived. After two weeks it counts as arrived.

    It writes only if there is something to do.
    """
    with db.read() as con:
        found = surely_there(con)
    if found:
        with db.write() as con:
            for row in surely_there(con):
                arrived(con, row)


@shop_router.get("")
def shop_shipments(shop_id: Id, part_id: Id, db: Db):
    with db.read() as con:
        orders.find_shop_part(con, part_id, shop_id)
        return of_part(con, part_id)


@shop_router.post("", status_code=201)
def send_parcel(
    shop_id: Id, part_id: Id, body: Parcel, db: Db, user: User, key: idempotency.Key = None
):
    action = f"parcel:{part_id}"
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], action, key, body)
        if done is not None:
            return done
        part = orders.find_shop_part(con, part_id, shop_id)
        if len({packed.line_id for packed in body.lines}) != len(body.lines):
            raise conflict("Name every line only once")
        shipment_id = con.execute(
            "INSERT INTO shipments (shop_order_id, carrier, tracking, sent_at) VALUES (?, ?, ?, ?)",
            (part_id, body.carrier, body.tracking, clock.now()),
        ).lastrowid
        for packed in body.lines:
            line = orders.find_line(con, part_id, packed.line_id)
            if packed.quantity > lines.waiting(line):
                raise conflict(f"Only {lines.waiting(line)} of {line['title']} have to be sent")
            reservations.use(con, line["id"], packed.quantity, f"order {part_id}")
            con.execute(
                "INSERT INTO shipment_lines (shipment_id, line_id, quantity) VALUES (?, ?, ?)",
                (shipment_id, line["id"], packed.quantity),
            )
            con.execute(
                "UPDATE order_lines SET shipped = shipped + ? WHERE id = ?",
                (packed.quantity, line["id"]),
            )
        timeline.add(con, part["order_id"], f"A parcel was sent with {body.carrier}", part_id)
        tell(con, part["buyer_id"], f"A parcel for order {part['order_id']} is on its way")
        fulfilment.refresh(con, part_id)
        answer = shipment_json(con, find(con, shipment_id))
        return idempotency.remember(con, user["id"], action, key, body, answer)


@buyer_router.get("/parts/{part_id}/shipments")
def my_shipments(part_id: Id, db: Db, user: User):
    with db.read() as con:
        orders.find_own_part(con, part_id, user["id"])
        return of_part(con, part_id)


@buyer_router.post("/shipments/{shipment_id}/arrived")
def say_arrived(shipment_id: Id, db: Db, user: User):
    """Only the buyer can say that a parcel has arrived, because then the shop gets the money."""
    with db.write() as con:
        shipment = find(con, shipment_id)
        if shipment is None:
            raise missing("Parcel")
        part = orders.find_part(con, shipment["shop_order_id"])
        if part["buyer_id"] != user["id"]:
            raise missing("Parcel")
        if shipment["delivered_at"] is None:
            arrived(con, shipment)
        return shipment_json(con, find(con, shipment_id))
