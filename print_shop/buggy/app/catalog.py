"""The print sizes with their prices."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .accounts import User
from .db import Db
from .fields import whole
from .permissions import require_staff

PAPERS = {"matte": 0, "glossy": 20}  # what one print costs more, in cents
Paper = Literal["matte", "glossy"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS sizes (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    short_side INTEGER NOT NULL,
    long_side INTEGER NOT NULL
);
INSERT OR IGNORE INTO sizes VALUES ('4x6', 'Small, 4 x 6 in', 45, 600, 900);
INSERT OR IGNORE INTO sizes VALUES ('5x7', 'Medium, 5 x 7 in', 75, 750, 1050);
INSERT OR IGNORE INTO sizes VALUES ('8x10', 'Large, 8 x 10 in', 290, 1200, 1500);
INSERT OR IGNORE INTO sizes VALUES ('12x18', 'Poster, 12 x 18 in', 1290, 1800, 2700);
"""

router = APIRouter(prefix="/api")


class NewPrice(BaseModel):
    price_cents: whole(1, 100_000)


def find_size(con, code: str):
    size = con.execute("SELECT * FROM sizes WHERE code = ?", (code,)).fetchone()
    if size is None:
        raise HTTPException(404, "There is no such size")
    return size


def require_enough_pixels(picture, size) -> None:
    short, long = sorted((picture["width"], picture["height"]))
    if short < size["short_side"] or long < size["long_side"]:
        raise HTTPException(409, f"{picture['name']} has too few pixels for {size['name']}")


@router.get("/sizes")
def sizes(db: Db):
    with db.read() as con:
        rows = con.execute("SELECT * FROM sizes ORDER BY price_cents, code").fetchall()
    return {"sizes": [dict(row) for row in rows], "papers": PAPERS}


@router.patch("/sizes/{code}")
def change_price(code: str, body: NewPrice, db: Db, user: User):
    require_staff(user)
    with db.write() as con:
        find_size(con, code)
        con.execute("UPDATE sizes SET price_cents = ? WHERE code = ?", (body.price_cents, code))
        return dict(find_size(con, code))
