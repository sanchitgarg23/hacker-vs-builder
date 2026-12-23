"""The history of a team."""
from typing import Annotated

from fastapi import APIRouter, Query

from . import clock
from .accounts import User
from .db import Db
from .fields import Id
from .permissions import require_member

SCHEMA = """
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""

PAGE_SIZE = 50

router = APIRouter(prefix="/api")


def record(con, team_id: int, user_id: int, action: str) -> None:
    con.execute(
        "INSERT INTO activity (team_id, user_id, action, created_at) VALUES (?, ?, ?, ?)",
        (team_id, user_id, action, clock.now()),
    )


@router.get("/teams/{team_id}/activity")
def team_activity(
    team_id: Id, db: Db, user: User, page: Annotated[int, Query(ge=1, le=100_000)] = 1
):
    """What happened in the team, newest first."""
    with db.read() as con:
        require_member(con, team_id, user)
        rows = con.execute(
            "SELECT users.name, action, activity.created_at FROM activity "
            "JOIN users ON users.id = user_id WHERE team_id = ? "
            "ORDER BY activity.id DESC LIMIT ? OFFSET ?",
            (team_id, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
        return [{**dict(row), "created_at": clock.iso(row["created_at"])} for row in rows]
