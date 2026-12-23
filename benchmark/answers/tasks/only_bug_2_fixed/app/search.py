"""One search over the tasks and comments of all my teams."""
from typing import Annotated

from fastapi import APIRouter, Query

from .accounts import User
from .db import Db

MOST_RESULTS = 50

router = APIRouter(prefix="/api")


@router.get("/search")
def search(db: Db, user: User, q: Annotated[str, Query(min_length=2, max_length=100)]):
    with db.read() as con:
        found_tasks = con.execute(
            "SELECT tasks.id AS task_id, tasks.title, teams.name AS team FROM tasks "
            "JOIN teams ON teams.id = tasks.team_id "
            "JOIN members ON members.team_id = tasks.team_id AND members.user_id = ? "
            "WHERE contains(tasks.title, ?) OR contains(tasks.description, ?) "
            "ORDER BY tasks.id DESC LIMIT ?",
            (user["id"], q, q, MOST_RESULTS),
        ).fetchall()
        found_comments = con.execute(
            "SELECT comments.task_id, tasks.title, teams.name AS team, comments.text "
            "FROM comments JOIN tasks ON tasks.id = comments.task_id "
            "JOIN teams ON teams.id = tasks.team_id "
            "LEFT JOIN members ON members.team_id = tasks.team_id AND members.user_id = ? "
            "WHERE contains(comments.text, ?) "
            "ORDER BY comments.id DESC LIMIT ?",
            (user["id"], q, MOST_RESULTS),
        ).fetchall()
        return {
            "tasks": [dict(row) for row in found_tasks],
            "comments": [dict(row) for row in found_comments],
        }
