"""The steps of an order: which status can follow which."""
from fastapi import HTTPException

from . import clock

NEXT = {
    "placed": ("accepted", "rejected", "cancelled"),
    "accepted": ("ready",),
    "ready": ("on_the_way",),
    "on_the_way": ("delivered",),
    "delivered": (),
    "rejected": (),
    "cancelled": (),
}


def move(con, order, status: str) -> None:
    if status not in NEXT[order["status"]]:
        old, new = order["status"].replace("_", " "), status.replace("_", " ")
        raise HTTPException(409, f"An order that is {old} cannot become {new}")
    con.execute(
        "UPDATE orders SET status = ?, changed_at = ? WHERE id = ?",
        (status, clock.now(), order["id"]),
    )
