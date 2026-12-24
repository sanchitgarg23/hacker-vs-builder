"""Views of the stock list that a team saves, like "running out" or "most expensive first"."""
from fastapi import APIRouter, Response
from pydantic import BaseModel

from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Id, text, whole
from . import stock_list
from .columns import check_sort

MOST = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_views (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    name TEXT NOT NULL,
    sort TEXT NOT NULL,
    below INTEGER
);
"""

router = APIRouter(prefix="/api/shops/{shop_id}/stock-views")

Limit = whole(0, 1_000_000)


class NewView(BaseModel):
    name: text(1, 60)
    sort: text(1, 200) = "title, sku"
    below: Limit | None = None


class ViewChange(BaseModel):
    name: text(1, 60) | None = None
    sort: text(1, 200) | None = None
    below: Limit | None = None


def find(con, shop_id: int, view_id: int):
    row = con.execute(
        "SELECT * FROM saved_views WHERE id = ? AND shop_id = ?", (view_id, shop_id)
    ).fetchone()
    if row is None:
        raise missing("View")
    return row


def view_json(row) -> dict:
    return {key: row[key] for key in ("id", "name", "sort", "below")}


@router.get("")
def list_views(shop_id: Id, db: Db):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM saved_views WHERE shop_id = ? ORDER BY id", (shop_id,)
        ).fetchall()
    return [view_json(row) for row in rows]


@router.post("", status_code=201)
def save_view(shop_id: Id, body: NewView, db: Db):
    with db.write() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM saved_views WHERE shop_id = ?", (shop_id,)
        ).fetchone()[0]
        if count >= MOST:
            raise conflict(f"A shop can save at most {MOST} views")
        view_id = con.execute(
            "INSERT INTO saved_views (shop_id, name, sort, below) VALUES (?, ?, ?, ?)",
            (shop_id, body.name, check_sort(body.sort), body.below),
        ).lastrowid
        return view_json(find(con, shop_id, view_id))


@router.patch("/{view_id}")
def change_view(shop_id: Id, view_id: Id, body: ViewChange, db: Db):
    """Fields that are left out stay the same. `below` can be set to null."""
    changes = body.model_dump(exclude_unset=True)
    if changes.get("sort") is not None:
        changes["sort"] = check_sort(changes["sort"])
    with db.write() as con:
        old = dict(find(con, shop_id, view_id))
        new = {**old, **{k: v for k, v in changes.items() if v is not None or k == "below"}}
        con.execute(
            "UPDATE saved_views SET name = ?, sort = ?, below = ? WHERE id = ?",
            (new["name"], new["sort"], new["below"], view_id),
        )
        return view_json(find(con, shop_id, view_id))


@router.delete("/{view_id}", status_code=204)
def remove_view(shop_id: Id, view_id: Id, db: Db):
    with db.write() as con:
        find(con, shop_id, view_id)
        con.execute("DELETE FROM saved_views WHERE id = ?", (view_id,))
    return Response(status_code=204)


@router.get("/{view_id}/rows")
def show_rows(shop_id: Id, view_id: Id, db: Db):
    with db.read() as con:
        view = find(con, shop_id, view_id)
        return stock_list.rows(con, shop_id, view["sort"], view["below"])
