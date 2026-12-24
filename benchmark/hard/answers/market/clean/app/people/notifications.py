"""Messages from the site to a person, shown on the page."""
from fastapi import APIRouter, Response

from ..core import clock
from ..core.db import Db
from ..core.fields import Page
from ..core.paging import paged, window
from .accounts import User

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    text TEXT NOT NULL,
    seen INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS notifications_by_user ON notifications (user_id, id);
"""

router = APIRouter(prefix="/api/notifications")


def tell(con, user_id: int, text: str) -> None:
    con.execute(
        "INSERT INTO notifications (user_id, text, created_at) VALUES (?, ?, ?)",
        (user_id, text, clock.now()),
    )


def tell_shop(con, shop_id: int, text: str) -> None:
    """Everybody in the team of the shop."""
    for row in con.execute(
        "SELECT user_id FROM shop_members WHERE shop_id = ?", (shop_id,)
    ).fetchall():
        tell(con, row["user_id"], text)


def notification_json(row) -> dict:
    return {
        "id": row["id"],
        "text": row["text"],
        "seen": bool(row["seen"]),
        "at": clock.iso(row["created_at"]),
    }


@router.get("")
def my_notifications(db: Db, user: User, page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (user["id"], *window(page)),
        ).fetchall()
        unseen = con.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND seen = 0", (user["id"],)
        ).fetchone()[0]
    return {**paged(rows, page, notification_json), "unseen": unseen}


@router.post("/seen", status_code=204)
def mark_seen(db: Db, user: User):
    with db.write() as con:
        con.execute("UPDATE notifications SET seen = 1 WHERE user_id = ?", (user["id"],))
    return Response(status_code=204)
