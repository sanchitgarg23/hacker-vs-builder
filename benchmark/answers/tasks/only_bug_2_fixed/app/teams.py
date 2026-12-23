"""Teams and their members."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from . import activity, clock
from .accounts import User
from .db import Db
from .fields import BodyId, Id, text
from .permissions import MANAGERS, NOT_ALLOWED, find_member, require_member

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
    team_id INTEGER NOT NULL REFERENCES teams(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    role TEXT NOT NULL,
    joined_at INTEGER NOT NULL,
    PRIMARY KEY (team_id, user_id)
);
"""

router = APIRouter(prefix="/api")


class TeamName(BaseModel):
    name: text(1, 80)


class RoleChange(BaseModel):
    role: Literal["admin", "member", "guest"]


class NewOwner(BaseModel):
    user_id: BodyId


def team_json(con, team_id: int, role: str) -> dict:
    team = con.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
    return {
        "id": team["id"],
        "name": team["name"],
        "my_role": role,
        "created_at": clock.iso(team["created_at"]),
    }


def members_json(con, team_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT users.id, users.name, users.email, members.role, members.joined_at "
        "FROM members JOIN users ON users.id = user_id WHERE team_id = ? "
        "ORDER BY joined_at, users.id",
        (team_id,),
    ).fetchall()
    return [{**dict(row), "joined_at": clock.iso(row["joined_at"])} for row in rows]


def add_member(con, team_id: int, user_id: int, role: str) -> None:
    con.execute(
        "INSERT INTO members (team_id, user_id, role, joined_at) VALUES (?, ?, ?, ?)",
        (team_id, user_id, role, clock.now()),
    )


def set_role(con, team_id: int, user_id: int, role: str) -> None:
    con.execute(
        "UPDATE members SET role = ? WHERE team_id = ? AND user_id = ?", (role, team_id, user_id)
    )
    if role == "guest":
        unassign(con, team_id, user_id)


def unassign(con, team_id: int, user_id: int) -> None:
    con.execute(
        "UPDATE tasks SET assignee_id = NULL WHERE team_id = ? AND assignee_id = ?",
        (team_id, user_id),
    )


def find_target(con, team_id: int, user_id: int):
    target = find_member(con, team_id, user_id)
    if target is None:
        raise HTTPException(404, "This person is not in the team")
    return target


@router.get("/teams")
def my_teams(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT team_id, role FROM members WHERE user_id = ? ORDER BY team_id", (user["id"],)
        ).fetchall()
        return [team_json(con, row["team_id"], row["role"]) for row in rows]


@router.post("/teams", status_code=201)
def add_team(body: TeamName, db: Db, user: User):
    with db.write() as con:
        team_id = con.execute(
            "INSERT INTO teams (name, created_at) VALUES (?, ?)", (body.name, clock.now())
        ).lastrowid
        add_member(con, team_id, user["id"], "owner")
        activity.record(con, team_id, user["id"], "created the team")
        return team_json(con, team_id, "owner")


@router.get("/teams/{team_id}")
def one_team(team_id: Id, db: Db, user: User):
    with db.read() as con:
        me = require_member(con, team_id, user)
        return {**team_json(con, team_id, me["role"]), "members": members_json(con, team_id)}


@router.patch("/teams/{team_id}")
def rename_team(team_id: Id, body: TeamName, db: Db, user: User):
    with db.write() as con:
        me = require_member(con, team_id, user, MANAGERS)
        con.execute("UPDATE teams SET name = ? WHERE id = ?", (body.name, team_id))
        activity.record(con, team_id, user["id"], f"renamed the team to {body.name}")
        return team_json(con, team_id, me["role"])


@router.patch("/teams/{team_id}/members/{user_id}")
def change_role(team_id: Id, user_id: Id, body: RoleChange, db: Db, user: User):
    with db.write() as con:
        me = require_member(con, team_id, user, MANAGERS)
        target = find_target(con, team_id, user_id)
        if target["role"] == "owner":
            raise HTTPException(409, "Give the team to somebody else first")
        if me["role"] != "owner" and "admin" in (target["role"], body.role):
            raise HTTPException(403, NOT_ALLOWED)
        set_role(con, team_id, user_id, body.role)
        activity.record(con, team_id, user["id"], f"changed a role to {body.role}")
        return members_json(con, team_id)


@router.delete("/teams/{team_id}/members/{user_id}", status_code=204)
def remove_member(team_id: Id, user_id: Id, db: Db, user: User):
    """Managers remove people. Everybody except the owner can also leave."""
    with db.write() as con:
        me = require_member(con, team_id, user)
        target = find_target(con, team_id, user_id)
        if target["role"] == "owner":
            raise HTTPException(409, "Give the team to somebody else first")
        if user_id != user["id"]:
            if me["role"] not in MANAGERS:
                raise HTTPException(403, NOT_ALLOWED)
            if me["role"] != "owner" and target["role"] == "admin":
                raise HTTPException(403, NOT_ALLOWED)
        unassign(con, team_id, user_id)
        con.execute("DELETE FROM members WHERE team_id = ? AND user_id = ?", (team_id, user_id))
        action = "left the team" if user_id == user["id"] else "removed a member"
        activity.record(con, team_id, user["id"], action)
    return Response(status_code=204)


@router.post("/teams/{team_id}/owner")
def give_team(team_id: Id, body: NewOwner, db: Db, user: User):
    """The owner gives the team to another member and becomes an admin."""
    with db.write() as con:
        require_member(con, team_id, user, ("owner",))
        target = find_target(con, team_id, body.user_id)
        if target["role"] == "guest" or body.user_id == user["id"]:
            raise HTTPException(409, "Choose another member who is not a guest")
        set_role(con, team_id, user["id"], "admin")
        set_role(con, team_id, body.user_id, "owner")
        activity.record(con, team_id, user["id"], "gave the team to a new owner")
        return members_json(con, team_id)
