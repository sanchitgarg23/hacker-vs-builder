"""Sending goods back. The buyer asks, the shop agrees, gets the goods and pays back."""
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..buying import lines, orders, timeline
from ..core import clock
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import BodyId, Id, Quantity, text
from ..delivery import shipments
from ..money import refunds
from ..people.accounts import User
from ..people.notifications import tell, tell_shop
from ..shops import warehouses
from ..stock import moves

TIME_TO_RETURN = 30 * clock.DAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS returns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_order_id INTEGER NOT NULL REFERENCES shop_orders(id),
    status TEXT NOT NULL DEFAULT 'asked'
        CHECK (status IN ('asked', 'agreed', 'refused', 'withdrawn', 'finished')),
    reason TEXT NOT NULL,
    answer TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS returns_by_part ON returns (shop_order_id);
CREATE TABLE IF NOT EXISTS return_lines (
    return_id INTEGER NOT NULL REFERENCES returns(id),
    line_id INTEGER NOT NULL REFERENCES order_lines(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (return_id, line_id)
);
"""

buyer_router = APIRouter(prefix="/api")
shop_router = APIRouter(prefix="/api/shops/{shop_id}/returns")


class ReturnedLine(BaseModel):
    line_id: BodyId
    quantity: Quantity


class NewReturn(BaseModel):
    lines: Annotated[list[ReturnedLine], Field(min_length=1, max_length=50)]
    reason: text(1, 1000)


class Decision(BaseModel):
    agree: bool
    answer: text(0, 1000) = ""


class Arrival(BaseModel):
    warehouse_id: BodyId
    can_be_sold: bool


def lines_of(con, return_id: int):
    return con.execute(
        "SELECT return_lines.*, title FROM return_lines JOIN order_lines ON order_lines.id = line_id "
        "WHERE return_id = ? ORDER BY line_id",
        (return_id,),
    ).fetchall()


def return_json(con, row) -> dict:
    return {
        "id": row["id"],
        "part_id": row["shop_order_id"],
        "status": row["status"],
        "reason": row["reason"],
        "answer": row["answer"],
        "at": clock.iso(row["created_at"]),
        "lines": [
            {key: line[key] for key in ("line_id", "title", "quantity")}
            for line in lines_of(con, row["id"])
        ],
    }


def find(con, return_id: int):
    row = con.execute("SELECT * FROM returns WHERE id = ?", (return_id,)).fetchone()
    if row is None:
        raise missing("Return")
    return row


def find_for_shop(con, return_id: int, shop_id: int):
    row = con.execute(
        "SELECT returns.*, buyer_id, order_id FROM returns "
        "JOIN shop_orders ON shop_orders.id = shop_order_id WHERE returns.id = ? AND shop_id = ?",
        (return_id, shop_id),
    ).fetchone()
    if row is None:
        raise missing("Return")
    return row


def can_go_back(con, line) -> int:
    """Pieces that have arrived and are not in another return."""
    asked = con.execute(
        "SELECT COALESCE(SUM(quantity), 0) FROM return_lines "
        "JOIN returns ON returns.id = return_id "
        "WHERE line_id = ? AND status IN ('asked', 'agreed')",
        (line["id"],),
    ).fetchone()[0]
    return shipments.delivered_pieces(con, line["id"]) - line["returned"] - asked


def set_status(con, return_id: int, status: str, answer: str | None = None) -> None:
    con.execute(
        "UPDATE returns SET status = ?, answer = COALESCE(?, answer) WHERE id = ?",
        (status, answer, return_id),
    )


@buyer_router.post("/parts/{part_id}/returns", status_code=201)
def ask_for_return(part_id: Id, body: NewReturn, db: Db, user: User):
    with db.write() as con:
        part = orders.find_own_part(con, part_id, user["id"])
        if part["delivered_at"] is None:
            raise conflict("Nothing has arrived yet")
        if clock.now() > part["delivered_at"] + TIME_TO_RETURN:
            raise conflict("The time for returns is over")
        if len({wanted.line_id for wanted in body.lines}) != len(body.lines):
            raise conflict("Name every line only once")
        return_id = con.execute(
            "INSERT INTO returns (shop_order_id, reason, created_at) VALUES (?, ?, ?)",
            (part_id, body.reason, clock.now()),
        ).lastrowid
        for wanted in body.lines:
            line = orders.find_line(con, part_id, wanted.line_id)
            if wanted.quantity > can_go_back(con, line):
                raise conflict(f"You cannot send back so many of {line['title']}")
            con.execute(
                "INSERT INTO return_lines (return_id, line_id, quantity) VALUES (?, ?, ?)",
                (return_id, line["id"], wanted.quantity),
            )
        timeline.add(con, part["order_id"], "The buyer wants to send something back", part_id)
        tell_shop(con, part["shop_id"], f"The buyer of order {part_id} wants to send something back")
        return return_json(con, find(con, return_id))


@buyer_router.get("/parts/{part_id}/returns")
def my_returns(part_id: Id, db: Db, user: User):
    with db.read() as con:
        orders.find_own_part(con, part_id, user["id"])
        rows = con.execute(
            "SELECT * FROM returns WHERE shop_order_id = ? ORDER BY id", (part_id,)
        ).fetchall()
        return [return_json(con, row) for row in rows]


@buyer_router.post("/returns/{return_id}/withdraw")
def withdraw(return_id: Id, db: Db, user: User):
    with db.write() as con:
        row = find(con, return_id)
        orders.find_own_part(con, row["shop_order_id"], user["id"])
        if row["status"] not in ("asked", "agreed"):
            raise conflict("This return is closed")
        set_status(con, return_id, "withdrawn")
        return return_json(con, find(con, return_id))


@shop_router.get("")
def shop_returns(shop_id: Id, db: Db):
    """The returns that still need work."""
    with db.read() as con:
        rows = con.execute(
            "SELECT returns.* FROM returns JOIN shop_orders ON shop_orders.id = shop_order_id "
            "WHERE shop_id = ? AND returns.status IN ('asked', 'agreed') ORDER BY returns.id",
            (shop_id,),
        ).fetchall()
        return [return_json(con, row) for row in rows]


@shop_router.post("/{return_id}/decide")
def decide(shop_id: Id, return_id: Id, body: Decision, db: Db):
    with db.write() as con:
        row = find_for_shop(con, return_id, shop_id)
        if row["status"] != "asked":
            raise conflict("This was decided already")
        set_status(con, return_id, "agreed" if body.agree else "refused", body.answer)
        answer = "agrees to" if body.agree else "refuses"
        tell(con, row["buyer_id"], f"The shop {answer} your return for order {row['order_id']}")
        return return_json(con, find(con, return_id))


@shop_router.post("/{return_id}/arrived")
def goods_are_back(shop_id: Id, return_id: Id, body: Arrival, db: Db):
    """The goods are here: put them on the shelf if they are still good, and pay the buyer back."""
    with db.write() as con:
        row = find_for_shop(con, return_id, shop_id)
        if row["status"] != "agreed":
            raise conflict("Only a return that was agreed can arrive")
        warehouses.find(con, shop_id, body.warehouse_id)
        part_id, pieces = row["shop_order_id"], []
        for returned in lines_of(con, return_id):
            line = orders.find_line(con, part_id, returned["line_id"])
            worth = lines.value(line, returned["quantity"])
            pieces.append((line["id"], min(worth, lines.left(line))))
            con.execute(
                "UPDATE order_lines SET returned = returned + ? WHERE id = ?",
                (returned["quantity"], line["id"]),
            )
            if body.can_be_sold:
                reason = f"came back from order {part_id}"
                moves.move(
                    con, line["variant_id"], body.warehouse_id, returned["quantity"], reason
                )
        set_status(con, return_id, "finished")
        timeline.add(con, row["order_id"], "The shop got the goods back", part_id)
        refunds.pay_back(con, part_id, pieces, "Goods sent back")
        return return_json(con, find(con, return_id))
