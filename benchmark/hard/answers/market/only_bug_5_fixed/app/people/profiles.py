"""What people see and change about themselves."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..core.db import Db
from ..core.fields import text
from ..money import points, wallet
from .accounts import User

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    phone TEXT NOT NULL DEFAULT ''
);
"""

router = APIRouter(prefix="/api/me")


class ProfileChange(BaseModel):
    name: text(1, 80) | None = None
    phone: text(0, 40) | None = None


def profile_json(con, user_id: int) -> dict:
    row = con.execute(
        "SELECT users.id, email, name, role, COALESCE(phone, '') AS phone FROM users "
        "LEFT JOIN profiles ON profiles.user_id = users.id WHERE users.id = ?",
        (user_id,),
    ).fetchone()
    shops = con.execute(
        "SELECT shops.id, shops.name, shop_members.role FROM shop_members "
        "JOIN shops ON shops.id = shop_id WHERE user_id = ? ORDER BY shops.id",
        (user_id,),
    ).fetchall()
    return {
        **dict(row),
        "points": points.balance(con, user_id),
        "wallet_cents": wallet.balance(con, user_id),
        "shops": [dict(shop) for shop in shops],
    }


@router.get("")
def my_profile(db: Db, user: User):
    with db.read() as con:
        return profile_json(con, user["id"])


@router.patch("")
def change_profile(body: ProfileChange, db: Db, user: User):
    with db.write() as con:
        if body.name is not None:
            con.execute("UPDATE users SET name = ? WHERE id = ?", (body.name, user["id"]))
        if body.phone is not None:
            con.execute(
                "INSERT INTO profiles (user_id, phone) VALUES (?, ?) "
                "ON CONFLICT (user_id) DO UPDATE SET phone = excluded.phone",
                (user["id"], body.phone),
            )
        return profile_json(con, user["id"])
