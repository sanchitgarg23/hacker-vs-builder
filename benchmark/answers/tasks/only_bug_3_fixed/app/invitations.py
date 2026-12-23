"""Inviting people by email. This version shows invitations on the site and sends no mail."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from . import activity, clock, teams
from .accounts import User
from .db import Db
from .fields import Email, Id
from .permissions import MANAGERS, NOT_ALLOWED, find_member, require_member

VALID_FOR = 7 * clock.DAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS invitations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    email TEXT NOT NULL,
    role TEXT NOT NULL,
    invited_by INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'pending',
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class NewInvitation(BaseModel):
    email: Email
    role: Literal["admin", "member", "guest"] = "member"


def invitation_json(con, row) -> dict:
    team = con.execute("SELECT name FROM teams WHERE id = ?", (row["team_id"],)).fetchone()
    return {
        "id": row["id"],
        "team": {"id": row["team_id"], "name": team["name"]},
        "email": row["email"],
        "role": row["role"],
        "status": row["status"],
        "expires_at": clock.iso(row["expires_at"]),
    }


def find_my_invitation(con, invitation_id: int, user: dict):
    row = con.execute("SELECT * FROM invitations WHERE id = ?", (invitation_id,)).fetchone()
    if row is None or row["email"] != user["email"]:
        raise HTTPException(404, "Invitation not found")
    if row["status"] != "pending":
        raise HTTPException(409, "This invitation is already closed")
    return row


def close(con, invitation_id: int, status: str) -> None:
    con.execute("UPDATE invitations SET status = ? WHERE id = ?", (status, invitation_id))


@router.get("/invitations")
def my_invitations(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM invitations WHERE email = ? AND status = 'pending' "
            "AND expires_at > ? ORDER BY id",
            (user["email"], clock.now()),
        ).fetchall()
        return [invitation_json(con, row) for row in rows]


@router.get("/teams/{team_id}/invitations")
def team_invitations(team_id: Id, db: Db, user: User):
    with db.read() as con:
        require_member(con, team_id, user, MANAGERS)
        rows = con.execute(
            "SELECT * FROM invitations WHERE team_id = ? AND status = 'pending' "
            "AND expires_at > ? ORDER BY id",
            (team_id, clock.now()),
        ).fetchall()
        return [invitation_json(con, row) for row in rows]


@router.post("/teams/{team_id}/invitations", status_code=201)
def invite(team_id: Id, body: NewInvitation, db: Db, user: User):
    now = clock.now()
    with db.write() as con:
        me = require_member(con, team_id, user, MANAGERS)
        if body.role == "admin" and me["role"] != "owner":
            raise HTTPException(403, NOT_ALLOWED)
        invited = con.execute("SELECT id FROM users WHERE email = ?", (body.email,)).fetchone()
        if invited is not None and find_member(con, team_id, invited["id"]) is not None:
            raise HTTPException(409, "This person is already in the team")
        waiting = con.execute(
            "SELECT 1 FROM invitations WHERE team_id = ? AND email = ? AND status = 'pending' "
            "AND expires_at > ?",
            (team_id, body.email, now),
        ).fetchone()
        if waiting is not None:
            raise HTTPException(409, "This person already has an invitation")
        invitation_id = con.execute(
            "INSERT INTO invitations (team_id, email, role, invited_by, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (team_id, body.email, body.role, user["id"], now, now + VALID_FOR),
        ).lastrowid
        activity.record(con, team_id, user["id"], "invited somebody")
        row = con.execute("SELECT * FROM invitations WHERE id = ?", (invitation_id,)).fetchone()
        return invitation_json(con, row)


@router.delete("/teams/{team_id}/invitations/{invitation_id}", status_code=204)
def take_back(team_id: Id, invitation_id: Id, db: Db, user: User):
    with db.write() as con:
        me = require_member(con, team_id, user, MANAGERS)
        row = con.execute(
            "SELECT role FROM invitations WHERE id = ? AND team_id = ? AND status = 'pending'",
            (invitation_id, team_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Invitation not found")
        if row["role"] == "admin" and me["role"] != "owner":
            raise HTTPException(403, NOT_ALLOWED)
        close(con, invitation_id, "taken_back")
    return Response(status_code=204)


@router.post("/invitations/{invitation_id}/accept")
def accept(invitation_id: Id, db: Db, user: User):
    with db.write() as con:
        invitation = find_my_invitation(con, invitation_id, user)
        if invitation["expires_at"] <= clock.now():
            raise HTTPException(409, "This invitation has expired")
        team_id = invitation["team_id"]
        close(con, invitation_id, "accepted")
        if find_member(con, team_id, user["id"]) is not None:
            raise HTTPException(409, "You are already in this team")
        teams.add_member(con, team_id, user["id"], invitation["role"])
        activity.record(con, team_id, user["id"], "joined the team")
        return teams.team_json(con, team_id, invitation["role"])


@router.post("/invitations/{invitation_id}/decline", status_code=204)
def decline(invitation_id: Id, db: Db, user: User):
    with db.write() as con:
        find_my_invitation(con, invitation_id, user)
        close(con, invitation_id, "declined")
    return Response(status_code=204)
