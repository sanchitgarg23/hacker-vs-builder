"""The address book of a buyer. Orders keep their own copy of the address."""
from fastapi import APIRouter, Response
from pydantic import BaseModel

from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Country, Id, text
from .accounts import User

MOST = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    street TEXT NOT NULL,
    city TEXT NOT NULL,
    postcode TEXT NOT NULL,
    country TEXT NOT NULL
);
"""

router = APIRouter(prefix="/api/addresses")


class Address(BaseModel):
    name: text(1, 80)
    street: text(1, 120)
    city: text(1, 80)
    postcode: text(1, 20)
    country: Country


def find_own(con, address_id: int, user_id: int) -> dict:
    row = con.execute(
        "SELECT * FROM addresses WHERE id = ? AND user_id = ?", (address_id, user_id)
    ).fetchone()
    if row is None:
        raise missing("Address")
    return dict(row)


def address_json(row) -> dict:
    return {key: row[key] for key in ("id", "name", "street", "city", "postcode", "country")}


@router.get("")
def my_addresses(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM addresses WHERE user_id = ? ORDER BY id", (user["id"],)
        ).fetchall()
    return [address_json(row) for row in rows]


@router.post("", status_code=201)
def add_address(body: Address, db: Db, user: User):
    with db.write() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM addresses WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
        if count >= MOST:
            raise conflict(f"You can keep at most {MOST} addresses")
        address_id = con.execute(
            "INSERT INTO addresses (user_id, name, street, city, postcode, country) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user["id"], body.name, body.street, body.city, body.postcode, body.country),
        ).lastrowid
        return address_json(find_own(con, address_id, user["id"]))


@router.put("/{address_id}")
def change_address(address_id: Id, body: Address, db: Db, user: User):
    with db.write() as con:
        find_own(con, address_id, user["id"])
        con.execute(
            "UPDATE addresses SET name = ?, street = ?, city = ?, postcode = ?, country = ? "
            "WHERE id = ?",
            (body.name, body.street, body.city, body.postcode, body.country, address_id),
        )
        return address_json(find_own(con, address_id, user["id"]))


@router.delete("/{address_id}", status_code=204)
def remove_address(address_id: Id, db: Db, user: User):
    with db.write() as con:
        find_own(con, address_id, user["id"])
        con.execute("DELETE FROM addresses WHERE id = ?", (address_id,))
    return Response(status_code=204)
