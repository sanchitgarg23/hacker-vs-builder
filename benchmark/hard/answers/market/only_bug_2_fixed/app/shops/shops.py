"""Shops: opening one, its public page and its settings."""
import sqlite3
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from ..core import audit, clock
from ..core.db import Db, like
from ..core.errors import conflict, missing
from ..core.fields import Id, Page, Search, text
from ..core.paging import paged, window
from ..people.accounts import User
from ..people.permissions import MANAGERS, find_shop, require_owner, require_team, role_in

COMMISSION = 1000  # basis points, so 10 percent
MOST_SHOPS = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS shops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'paused', 'closed')),
    suspended INTEGER NOT NULL DEFAULT 0,
    commission_bp INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shop_members (
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    role TEXT NOT NULL CHECK (role IN ('owner', 'manager', 'packer')),
    joined_at INTEGER NOT NULL,
    PRIMARY KEY (shop_id, user_id)
);
"""

router = APIRouter(prefix="/api/shops")


class NewShop(BaseModel):
    name: text(2, 60)
    description: text(0, 1000) = ""


class ShopChange(BaseModel):
    name: text(2, 60) | None = None
    description: text(0, 1000) | None = None
    status: Literal["open", "paused"] | None = None


def public_json(shop) -> dict:
    return {
        "id": shop["id"],
        "name": shop["name"],
        "description": shop["description"],
        "open": shop["status"] == "open" and not shop["suspended"],
    }


def team_json(shop, role: str) -> dict:
    return {
        **public_json(shop),
        "status": shop["status"],
        "suspended": bool(shop["suspended"]),
        "commission_bp": shop["commission_bp"],
        "my_role": role,
    }


@router.get("")
def list_shops(db: Db, q: Search = "", page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM shops WHERE status = 'open' AND suspended = 0 "
            "AND casefold(name) LIKE ? ESCAPE '!' ORDER BY name, id LIMIT ? OFFSET ?",
            (like(q), *window(page)),
        ).fetchall()
    return paged(rows, page, public_json)


@router.post("", status_code=201)
def open_shop(body: NewShop, db: Db, user: User):
    with db.write() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM shops WHERE owner_id = ? AND status != 'closed'", (user["id"],)
        ).fetchone()[0]
        if count >= MOST_SHOPS:
            raise conflict(f"You can own at most {MOST_SHOPS} shops")
        try:
            shop_id = con.execute(
                "INSERT INTO shops (owner_id, name, description, commission_bp, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (user["id"], body.name, body.description, COMMISSION, clock.now()),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise conflict("There is already a shop with this name")
        con.execute(
            "INSERT INTO shop_members (shop_id, user_id, role, joined_at) VALUES (?, ?, 'owner', ?)",
            (shop_id, user["id"], clock.now()),
        )
        audit.write(con, shop_id, user["id"], "opened the shop")
        return team_json(find_shop(con, shop_id), "owner")


@router.get("/{shop_id}")
def show_shop(shop_id: Id, db: Db):
    with db.read() as con:
        shop = find_shop(con, shop_id)
    if shop["status"] == "closed" or shop["suspended"]:
        raise missing("Shop")
    return public_json(shop)


@router.patch("/{shop_id}")
def change_shop(shop_id: Id, body: ShopChange, db: Db, user: User):
    with db.write() as con:
        shop = require_team(con, user, shop_id, MANAGERS)
        if shop["status"] == "closed":
            raise conflict("This shop is closed")
        new = {**dict(shop), **body.model_dump(exclude_none=True)}
        try:
            con.execute(
                "UPDATE shops SET name = ?, description = ?, status = ? WHERE id = ?",
                (new["name"], new["description"], new["status"], shop_id),
            )
        except sqlite3.IntegrityError:
            raise conflict("There is already a shop with this name")
        audit.write(con, shop_id, user["id"], "changed the settings")
        shop = find_shop(con, shop_id)
        role = role_in(con, shop_id, user["id"])
    return team_json(shop, role)


@router.post("/{shop_id}/close")
def close_shop(shop_id: Id, db: Db, user: User):
    """A shop can close when all of its orders are finished. This cannot be undone."""
    with db.write() as con:
        shop = require_owner(con, user, shop_id)
        if shop["status"] == "closed":
            raise conflict("This shop is closed")
        running = con.execute(
            "SELECT COUNT(*) FROM shop_orders JOIN orders ON orders.id = order_id "
            "WHERE shop_id = ? AND shop_orders.status NOT IN ('delivered', 'cancelled') "
            "AND orders.status NOT IN ('cancelled', 'expired')",
            (shop_id,),
        ).fetchone()[0]
        if running:
            raise conflict("Finish the open orders first")
        con.execute("UPDATE shops SET status = 'closed' WHERE id = ?", (shop_id,))
        audit.write(con, shop_id, user["id"], "closed the shop")
    return {"id": shop_id, "status": "closed"}
