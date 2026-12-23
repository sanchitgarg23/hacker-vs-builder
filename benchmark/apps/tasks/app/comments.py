"""Comments under a task. Everybody in the team can write them, guests too."""
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from . import clock, tasks
from .accounts import User
from .db import Db
from .fields import Id, text
from .permissions import MANAGERS, NOT_ALLOWED, require_member

SCHEMA = """
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    author_id INTEGER NOT NULL REFERENCES users(id),
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    edited_at INTEGER
);
CREATE INDEX IF NOT EXISTS comments_by_task ON comments (task_id);
"""

router = APIRouter(prefix="/api")


class CommentText(BaseModel):
    text: text(1, 2000)


def comment_json(con, row) -> dict:
    return {
        "id": row["id"],
        "author": tasks.person(con, row["author_id"]),
        "text": row["text"],
        "created_at": clock.iso(row["created_at"]),
        "edited_at": clock.iso(row["edited_at"]),
    }


def find_comment(con, comment_id: int, user: dict):
    """The comment and the user's membership in its team."""
    row = con.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Not found")
    task = tasks.find_task(con, row["task_id"])
    return row, require_member(con, task["team_id"], user)


@router.get("/tasks/{task_id}/comments")
def task_comments(task_id: Id, db: Db, user: User):
    with db.read() as con:
        require_member(con, tasks.find_task(con, task_id)["team_id"], user)
        rows = con.execute(
            "SELECT * FROM comments WHERE task_id = ? ORDER BY id", (task_id,)
        ).fetchall()
        return [comment_json(con, row) for row in rows]


@router.post("/tasks/{task_id}/comments", status_code=201)
def add_comment(task_id: Id, body: CommentText, db: Db, user: User):
    with db.write() as con:
        require_member(con, tasks.find_task(con, task_id)["team_id"], user)
        comment_id = con.execute(
            "INSERT INTO comments (task_id, author_id, text, created_at) VALUES (?, ?, ?, ?)",
            (task_id, user["id"], body.text, clock.now()),
        ).lastrowid
        row = con.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone()
        return comment_json(con, row)


@router.patch("/comments/{comment_id}")
def edit_comment(comment_id: Id, body: CommentText, db: Db, user: User):
    with db.write() as con:
        comment, _ = find_comment(con, comment_id, user)
        if comment["author_id"] != user["id"]:
            raise HTTPException(403, NOT_ALLOWED)
        con.execute(
            "UPDATE comments SET text = ?, edited_at = ? WHERE id = ?",
            (body.text, clock.now(), comment_id),
        )
        row = con.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone()
        return comment_json(con, row)


@router.delete("/comments/{comment_id}", status_code=204)
def remove_comment(comment_id: Id, db: Db, user: User):
    with db.write() as con:
        comment, me = find_comment(con, comment_id, user)
        if comment["author_id"] != user["id"] and me["role"] not in MANAGERS:
            raise HTTPException(403, NOT_ALLOWED)
        con.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
    return Response(status_code=204)
