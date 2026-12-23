"""Personal details: what members keep about themselves, and what others may see."""
from fastapi import APIRouter
from pydantic import BaseModel

from .accounts import User
from .db import Db
from .fields import text

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    phone TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    health_notes TEXT NOT NULL DEFAULT ''
);
"""

router = APIRouter(prefix="/api")


class ProfileChange(BaseModel):
    name: text(1, 80) | None = None
    phone: text(0, 30) | None = None
    bio: text(0, 500) | None = None
    health_notes: text(0, 1000) | None = None


def load(con, user_id: int):
    return con.execute(
        "SELECT users.id, users.email, users.name, users.role, "
        "COALESCE(phone, '') AS phone, COALESCE(bio, '') AS bio, "
        "COALESCE(health_notes, '') AS health_notes "
        "FROM users LEFT JOIN profiles ON profiles.user_id = users.id "
        "WHERE users.id = ?",
        (user_id,),
    ).fetchone()


def public_card(person) -> dict:
    return {"id": person["id"], "name": person["name"], "bio": person["bio"]}


def contact_card(person) -> dict:
    return {
        **public_card(person),
        "phone": person["phone"],
        "health_notes": person["health_notes"],
    }


@router.get("/me")
def my_profile(db: Db, user: User):
    with db.read() as con:
        return dict(load(con, user["id"]))


@router.patch("/me")
def change_my_profile(body: ProfileChange, db: Db, user: User):
    changes = body.model_dump(exclude_none=True)
    with db.write() as con:
        con.execute("INSERT OR IGNORE INTO profiles (user_id) VALUES (?)", (user["id"],))
        if "name" in changes:
            con.execute(
                "UPDATE users SET name = ? WHERE id = ?", (changes["name"], user["id"])
            )
        old = load(con, user["id"])
        con.execute(
            "UPDATE profiles SET phone = ?, bio = ?, health_notes = ? WHERE user_id = ?",
            (
                changes.get("phone", old["phone"]),
                changes.get("bio", old["bio"]),
                changes.get("health_notes", old["health_notes"]),
                user["id"],
            ),
        )
        return dict(load(con, user["id"]))


@router.get("/trainers")
def trainers(db: Db):
    with db.read() as con:
        ids = con.execute(
            "SELECT id FROM users WHERE role = 'trainer' ORDER BY name, id"
        ).fetchall()
        return [public_card(load(con, row["id"])) for row in ids]
