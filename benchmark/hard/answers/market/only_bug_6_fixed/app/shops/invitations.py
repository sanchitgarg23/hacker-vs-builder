"""Invitations to the team of a shop. A person sees them after logging in with that email."""
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel

from ..core import audit, clock
from ..core.db import Db
from ..core.errors import conflict, forbidden, missing
from ..core.fields import Email, Id
from ..people.accounts import User
from ..people.permissions import MANAGERS, require_team, role_in

VALID = 7 * clock.DAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS invitations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    email TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('manager', 'packer')),
    status TEXT NOT NULL DEFAULT 'open',
    expires_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Invitation(BaseModel):
    email: Email
    role: Literal["manager", "packer"]


def withdraw_open(con, shop_id: int, email: str) -> None:
    con.execute(
        "UPDATE invitations SET status = 'withdrawn' "
        "WHERE shop_id = ? AND email = ? AND status = 'open'",
        (shop_id, email),
    )


def withdraw_for(con, shop_id: int, user_id: int) -> None:
    email = con.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()["email"]
    withdraw_open(con, shop_id, email)


def invitation_json(row) -> dict:
    return {
        "id": row["id"],
        "shop_id": row["shop_id"],
        "email": row["email"],
        "role": row["role"],
        "expires_at": clock.iso(row["expires_at"]),
    }


def find_for(con, invitation_id: int, user: dict):
    row = con.execute(
        "SELECT * FROM invitations WHERE id = ? AND email = ? AND status = 'open'",
        (invitation_id, user["email"]),
    ).fetchone()
    if row is None:
        raise missing("Invitation")
    if row["expires_at"] <= clock.now():
        raise conflict("This invitation has expired")
    return row


@router.get("/shops/{shop_id}/invitations")
def shop_invitations(shop_id: Id, db: Db, user: User):
    with db.read() as con:
        require_team(con, user, shop_id, MANAGERS)
        rows = con.execute(
            "SELECT * FROM invitations WHERE shop_id = ? AND status = 'open' AND expires_at > ? "
            "ORDER BY id",
            (shop_id, clock.now()),
        ).fetchall()
    return [invitation_json(row) for row in rows]


@router.post("/shops/{shop_id}/invitations", status_code=201)
def invite(shop_id: Id, body: Invitation, db: Db, user: User):
    """A new invitation replaces an older one for the same person."""
    with db.write() as con:
        require_team(con, user, shop_id, MANAGERS)
        if body.role == "manager" and role_in(con, shop_id, user["id"]) != "owner":
            raise forbidden("Only the owner can invite managers")
        member = con.execute(
            "SELECT 1 FROM shop_members JOIN users ON users.id = user_id "
            "WHERE shop_id = ? AND email = ?",
            (shop_id, body.email),
        ).fetchone()
        if member:
            raise conflict("This person is already in the team")
        withdraw_open(con, shop_id, body.email)
        invitation_id = con.execute(
            "INSERT INTO invitations (shop_id, email, role, expires_at) VALUES (?, ?, ?, ?)",
            (shop_id, body.email, body.role, clock.now() + VALID),
        ).lastrowid
        audit.write(con, shop_id, user["id"], "invited somebody", f"{body.email}: {body.role}")
        row = con.execute("SELECT * FROM invitations WHERE id = ?", (invitation_id,)).fetchone()
        return invitation_json(row)


@router.delete("/shops/{shop_id}/invitations/{invitation_id}", status_code=204)
def withdraw(shop_id: Id, invitation_id: Id, db: Db, user: User):
    with db.write() as con:
        require_team(con, user, shop_id, MANAGERS)
        changed = con.execute(
            "UPDATE invitations SET status = 'withdrawn' "
            "WHERE id = ? AND shop_id = ? AND status = 'open'",
            (invitation_id, shop_id),
        ).rowcount
        if not changed:
            raise missing("Invitation")
    return Response(status_code=204)


@router.get("/invitations")
def my_invitations(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT invitations.*, shops.name AS shop_name FROM invitations "
            "JOIN shops ON shops.id = shop_id "
            "WHERE email = ? AND invitations.status = 'open' AND expires_at > ? "
            "ORDER BY invitations.id",
            (user["email"], clock.now()),
        ).fetchall()
    return [{**invitation_json(row), "shop": row["shop_name"]} for row in rows]


@router.post("/invitations/{invitation_id}/accept")
def accept(invitation_id: Id, db: Db, user: User):
    with db.write() as con:
        row = find_for(con, invitation_id, user)
        con.execute("UPDATE invitations SET status = 'accepted' WHERE id = ?", (invitation_id,))
        con.execute(
            "INSERT INTO shop_members (shop_id, user_id, role, joined_at) VALUES (?, ?, ?, ?)",
            (row["shop_id"], user["id"], row["role"], clock.now()),
        )
        audit.write(con, row["shop_id"], user["id"], "joined the team", row["role"])
    return {"shop_id": row["shop_id"], "role": row["role"]}


@router.post("/invitations/{invitation_id}/decline", status_code=204)
def decline(invitation_id: Id, db: Db, user: User):
    with db.write() as con:
        find_for(con, invitation_id, user)
        con.execute("UPDATE invitations SET status = 'declined' WHERE id = ?", (invitation_id,))
    return Response(status_code=204)
