"""Roles in a team and what each role may do.

owner: everything. admin: runs the team, but not the other admins.
member: creates tasks and works on their own. guest: reads and comments.
"""
from fastapi import HTTPException

MANAGERS = ("owner", "admin")
WORKERS = ("owner", "admin", "member")
NOT_ALLOWED = "You are not allowed to do this"


def find_member(con, team_id: int, user_id: int):
    return con.execute(
        "SELECT * FROM members WHERE team_id = ? AND user_id = ?", (team_id, user_id)
    ).fetchone()


def require_member(con, team_id: int, user: dict, roles: tuple = ()):
    """The user's membership. People outside the team are told that it does not exist."""
    member = find_member(con, team_id, user["id"])
    if member is None:
        raise HTTPException(404, "Not found")
    if roles and member["role"] not in roles:
        raise HTTPException(403, NOT_ALLOWED)
    return member


def require_task_editor(con, task, user: dict) -> None:
    """Managers edit every task. Members edit tasks they created or work on."""
    member = require_member(con, task["team_id"], user, WORKERS)
    if member["role"] in MANAGERS:
        return
    if user["id"] not in (task["creator_id"], task["assignee_id"]):
        raise HTTPException(403, NOT_ALLOWED)
