"""What happened to an order, in order of time.

Buyers see the entries of their whole order, shops see the entries of their own part. Entries that
are internal are for the support staff only.
"""
from ..core import clock

SCHEMA = """
CREATE TABLE IF NOT EXISTS timeline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    shop_order_id INTEGER REFERENCES shop_orders(id),
    text TEXT NOT NULL,
    internal INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS timeline_by_order ON timeline (order_id, id);
"""


def add(con, order_id: int, text: str, part_id: int | None = None, internal: bool = False) -> None:
    con.execute(
        "INSERT INTO timeline (order_id, shop_order_id, text, internal, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (order_id, part_id, text, int(internal), clock.now()),
    )


def _entries(con, where: str, *values) -> list[dict]:
    rows = con.execute(
        f"SELECT * FROM timeline WHERE {where} ORDER BY id", values
    ).fetchall()
    return [
        {
            "part_id": row["shop_order_id"],
            "text": row["text"],
            "at": clock.iso(row["created_at"]),
        }
        for row in rows
    ]


def for_buyer(con, order_id: int) -> list[dict]:
    return _entries(con, "order_id = ? AND internal = 0", order_id)


def for_shop(con, part_id: int) -> list[dict]:
    return _entries(con, "shop_order_id = ? AND internal = 0", part_id)


def for_support(con, order_id: int, user_id: int) -> list[dict]:
    """Everything, but no internal entries about a shop that this supporter works for."""
    return _entries(
        con,
        "order_id = ? AND (internal = 0 OR NOT EXISTS (SELECT 1 FROM shop_orders "
        "JOIN shop_members ON shop_members.shop_id = shop_orders.shop_id "
        "WHERE shop_orders.id = timeline.shop_order_id AND shop_members.user_id = ?))",
        order_id,
        user_id,
    )
