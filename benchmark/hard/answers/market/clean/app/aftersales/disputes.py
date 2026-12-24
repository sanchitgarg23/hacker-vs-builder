"""Disputes between a buyer and a shop. The support staff decide them, see cases.py."""
import sqlite3

from fastapi import APIRouter
from pydantic import BaseModel

from ..buying import orders, timeline
from ..core import clock
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Id, text
from ..people.accounts import User
from ..people.notifications import tell, tell_shop
from ..people.permissions import has_part_in

TIME_TO_COMPLAIN = 60 * clock.DAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS disputes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_order_id INTEGER NOT NULL REFERENCES shop_orders(id),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_review', 'closed')),
    assigned_to INTEGER REFERENCES users(id),
    outcome TEXT,
    created_at INTEGER NOT NULL,
    closed_at INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS one_dispute ON disputes (shop_order_id) WHERE status != 'closed';
CREATE TABLE IF NOT EXISTS dispute_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dispute_id INTEGER NOT NULL REFERENCES disputes(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    side TEXT NOT NULL CHECK (side IN ('buyer', 'shop', 'support')),
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Message(BaseModel):
    text: text(1, 2000)


def find(con, dispute_id: int):
    row = con.execute(
        "SELECT disputes.*, order_id, buyer_id, shop_id FROM disputes "
        "JOIN shop_orders ON shop_orders.id = shop_order_id WHERE disputes.id = ?",
        (dispute_id,),
    ).fetchone()
    if row is None:
        raise missing("Dispute")
    return row


def find_for_party(con, dispute_id: int, user_id: int):
    """The dispute, for its buyer and the team of its shop."""
    row = find(con, dispute_id)
    if not has_part_in(con, user_id, row):
        raise missing("Dispute")
    return row


def add_message(con, dispute_id: int, user_id: int, side: str, content: str) -> None:
    """The side is written down, because the case can go to another supporter later."""
    con.execute(
        "INSERT INTO dispute_messages (dispute_id, user_id, side, text, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (dispute_id, user_id, side, content, clock.now()),
    )


def dispute_json(con, row) -> dict:
    messages = con.execute(
        "SELECT * FROM dispute_messages WHERE dispute_id = ? ORDER BY id", (row["id"],)
    ).fetchall()
    return {
        "id": row["id"],
        "part_id": row["shop_order_id"],
        "status": row["status"],
        "outcome": row["outcome"],
        "opened_at": clock.iso(row["created_at"]),
        "closed_at": clock.iso(row["closed_at"]),
        "messages": [
            {
                "from": message["side"],
                "text": message["text"],
                "at": clock.iso(message["created_at"]),
            }
            for message in messages
        ],
    }


def close(con, dispute, outcome: str) -> None:
    con.execute(
        "UPDATE disputes SET status = 'closed', outcome = ?, closed_at = ? WHERE id = ?",
        (outcome, clock.now(), dispute["id"]),
    )
    timeline.add(con, dispute["order_id"], f"The dispute ended: {outcome}", dispute["shop_order_id"])


def money_on_hold(con, shop_id: int) -> int:
    """Money that a shop has received for orders with a dispute that is not decided."""
    return con.execute(
        "SELECT COALESCE(SUM(total_cents - refunded_cents - fee_cents), 0) FROM shop_orders "
        "WHERE shop_id = ? AND released_at IS NOT NULL AND id IN "
        "(SELECT shop_order_id FROM disputes WHERE status != 'closed')",
        (shop_id,),
    ).fetchone()[0]


@router.post("/parts/{part_id}/dispute", status_code=201)
def open_dispute(part_id: Id, body: Message, db: Db, user: User):
    with db.write() as con:
        part = orders.find_own_part(con, part_id, user["id"])
        if part["status"] in ("unpaid", "cancelled"):
            raise conflict("There is nothing to argue about in this order")
        if (
            part["status"] == "delivered"
            and clock.now() > part["delivered_at"] + TIME_TO_COMPLAIN
        ):
            raise conflict("The time for complaints is over")
        try:
            dispute_id = con.execute(
                "INSERT INTO disputes (shop_order_id, created_at) VALUES (?, ?)",
                (part_id, clock.now()),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise conflict("There is already a dispute about this order")
        add_message(con, dispute_id, user["id"], "buyer", body.text)
        timeline.add(con, part["order_id"], "The buyer opened a dispute", part_id)
        tell_shop(con, part["shop_id"], f"The buyer opened a dispute about order {part_id}")
        return dispute_json(con, find(con, dispute_id))


@router.get("/shops/{shop_id}/disputes")
def shop_disputes(shop_id: Id, db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT disputes.*, order_id, buyer_id, shop_id FROM disputes "
            "JOIN shop_orders ON shop_orders.id = shop_order_id WHERE shop_id = ? "
            "ORDER BY disputes.id DESC",
            (shop_id,),
        ).fetchall()
        return [dispute_json(con, row) for row in rows if has_part_in(con, user["id"], row)]


@router.get("/disputes/{dispute_id}")
def show_dispute(dispute_id: Id, db: Db, user: User):
    with db.read() as con:
        return dispute_json(con, find_for_party(con, dispute_id, user["id"]))


@router.post("/disputes/{dispute_id}/messages", status_code=201)
def write_message(dispute_id: Id, body: Message, db: Db, user: User):
    with db.write() as con:
        row = find_for_party(con, dispute_id, user["id"])
        if row["status"] == "closed":
            raise conflict("This dispute is closed")
        side = "buyer" if user["id"] == row["buyer_id"] else "shop"
        add_message(con, dispute_id, user["id"], side, body.text)
        if side == "buyer":
            tell_shop(con, row["shop_id"], f"New message in dispute {dispute_id}")
        else:
            tell(con, row["buyer_id"], f"New message in dispute {dispute_id}")
        return dispute_json(con, find(con, dispute_id))


@router.post("/disputes/{dispute_id}/withdraw")
def withdraw(dispute_id: Id, db: Db, user: User):
    """The buyer is satisfied."""
    with db.write() as con:
        row = find_for_party(con, dispute_id, user["id"])
        if row["buyer_id"] != user["id"]:
            raise missing("Dispute")
        if row["status"] == "closed":
            raise conflict("This dispute is closed")
        close(con, row, "withdrawn by the buyer")
        return dispute_json(con, find(con, dispute_id))
