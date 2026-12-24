"""Pieces promised to an order. They stay on the shelf until they are packed.

`quantity` is how many pieces an order holds in one warehouse, `used` how many of them were packed.
"""
from ..core.errors import conflict
from . import moves

SCHEMA = """
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    line_id INTEGER NOT NULL REFERENCES order_lines(id),
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
    quantity INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    CHECK (used BETWEEN 0 AND quantity)
);
CREATE INDEX IF NOT EXISTS reservations_by_line ON reservations (line_id);
"""


def change_reserved(con, variant_id: int, warehouse_id: int, change: int) -> None:
    con.execute(
        "UPDATE stock_levels SET reserved = reserved + ? "
        "WHERE variant_id = ? AND warehouse_id = ?",
        (change, variant_id, warehouse_id),
    )


def reserve(con, line_id: int, variant_id: int, quantity: int, title: str) -> None:
    """Hold pieces for an order line, from more than one warehouse if necessary."""
    rows = con.execute(
        "SELECT warehouse_id, on_hand - reserved AS free FROM stock_levels "
        "JOIN warehouses ON warehouses.id = warehouse_id "
        "WHERE variant_id = ? AND active = 1 AND on_hand > reserved ORDER BY priority, warehouse_id",
        (variant_id,),
    ).fetchall()
    if sum(row["free"] for row in rows) < quantity:
        raise conflict(f"There is not enough of {title}")
    for row in rows:
        taken = min(quantity, row["free"])
        if taken == 0:
            break
        con.execute(
            "INSERT INTO reservations (line_id, variant_id, warehouse_id, quantity) "
            "VALUES (?, ?, ?, ?)",
            (line_id, variant_id, row["warehouse_id"], taken),
        )
        change_reserved(con, variant_id, row["warehouse_id"], taken)
        quantity -= taken


def of_line(con, line_id: int):
    return con.execute(
        "SELECT * FROM reservations WHERE line_id = ? ORDER BY id", (line_id,)
    ).fetchall()


def use(con, line_id: int, quantity: int, reason: str) -> None:
    """The pieces leave the shelf and go into a parcel."""
    for row in of_line(con, line_id):
        taken = min(quantity, row["quantity"] - row["used"])
        if taken == 0:
            continue
        change_reserved(con, row["variant_id"], row["warehouse_id"], -taken)
        moves.move(con, row["variant_id"], row["warehouse_id"], -taken, reason)
        con.execute("UPDATE reservations SET used = used + ? WHERE id = ?", (taken, row["id"]))
        quantity -= taken
    if quantity:
        raise conflict("These pieces are not reserved")


def release(con, line_id: int) -> None:
    """The order does not need the rest any more, so it can be sold again."""
    for row in of_line(con, line_id):
        left = row["quantity"] - row["used"]
        change_reserved(con, row["variant_id"], row["warehouse_id"], -left)
        con.execute("UPDATE reservations SET quantity = used WHERE id = ?", (row["id"],))
