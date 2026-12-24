"""Discount codes. A code is used by an order until that order is cancelled."""
import sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, model_validator

from . import clock
from .accounts import User
from .db import Db
from .fields import Moment, text, whole
from .permissions import require_staff

SCHEMA = """
CREATE TABLE IF NOT EXISTS codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    value INTEGER NOT NULL,
    minimum_cents INTEGER NOT NULL,
    ends_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class NewCode(BaseModel):
    code: text(3, 30)
    kind: Literal["percent", "amount"]
    value: whole(1, 100_000)
    minimum_cents: whole(0, 10_000_000) = 0
    ends_at: Moment

    @model_validator(mode="after")
    def percent_is_possible(self):
        if self.kind == "percent" and self.value > 100:
            raise ValueError("a percentage can be at most 100")
        return self


def code_json(code) -> dict:
    return {**dict(code), "ends_at": clock.iso(code["ends_at"])}


def find_usable(con, text_: str, user_id: int, order_id: int | None, prints_cents: int):
    """The code, if this customer can use it for this order now."""
    code = con.execute("SELECT * FROM codes WHERE code = ?", (text_.upper(),)).fetchone()
    if code is None or code["ends_at"] <= clock.now():
        raise HTTPException(409, "This code is not valid")
    used = con.execute(
        "SELECT 1 FROM orders WHERE user_id = ? AND code_id = ? AND status != 'cancelled' AND id IS NOT ?",
        (user_id, code["id"], order_id),
    ).fetchone()
    if used:
        raise HTTPException(409, "You have already used this code")
    if prints_cents < code["minimum_cents"]:
        raise HTTPException(409, f"This code needs prints for ${code['minimum_cents'] / 100:.2f} or more")
    return code


def discount(code, prints_cents: int) -> int:
    if code["kind"] == "percent":
        return prints_cents * code["value"] // 100
    return min(code["value"], prints_cents)


@router.get("/codes")
def all_codes(db: Db, user: User):
    require_staff(user)
    with db.read() as con:
        return [code_json(row) for row in con.execute("SELECT * FROM codes ORDER BY id DESC")]


@router.post("/codes", status_code=201)
def add_code(body: NewCode, db: Db, user: User):
    require_staff(user)
    if body.ends_at <= clock.now():
        raise HTTPException(422, "The end is in the past")
    with db.write() as con:
        try:
            code_id = con.execute(
                "INSERT INTO codes (code, kind, value, minimum_cents, ends_at) VALUES (?, ?, ?, ?, ?)",
                (body.code.upper(), body.kind, body.value, body.minimum_cents, body.ends_at),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This code exists already")
        return code_json(con.execute("SELECT * FROM codes WHERE id = ?", (code_id,)).fetchone())
