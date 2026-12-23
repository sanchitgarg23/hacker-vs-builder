"""Tasks of a team."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from . import activity, clock
from .accounts import User
from .db import Db
from .fields import BodyId, Id, Moment, text
from .permissions import (
    MANAGERS,
    NOT_ALLOWED,
    WORKERS,
    find_member,
    require_member,
    require_task_editor,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    creator_id INTEGER NOT NULL REFERENCES users(id),
    assignee_id INTEGER REFERENCES users(id),
    waits_for INTEGER REFERENCES tasks(id),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'todo',
    due_at INTEGER,
    created_at INTEGER NOT NULL,
    changed_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS tasks_by_team ON tasks (team_id);
"""

Status = Literal["todo", "doing", "done"]

router = APIRouter(prefix="/api")


class NewTask(BaseModel):
    title: text(1, 150)
    description: text(0, 5000) = ""
    assignee_id: BodyId | None = None
    waits_for: BodyId | None = None
    due_at: Moment | None = None


class TaskChange(BaseModel):
    """Fields that are left out stay the same. null clears the last three."""

    title: text(1, 150) | None = None
    description: text(0, 5000) | None = None
    status: Status | None = None
    assignee_id: BodyId | None = None
    waits_for: BodyId | None = None
    due_at: Moment | None = None


CLEARABLE = ("assignee_id", "waits_for", "due_at")


def find_task(con, task_id: int):
    row = con.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Not found")
    return row


def person(con, user_id: int | None) -> dict | None:
    if user_id is None:
        return None
    row = con.execute("SELECT id, name FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row)


def task_json(con, task) -> dict:
    comments = con.execute(
        "SELECT COUNT(*) FROM comments WHERE task_id = ?", (task["id"],)
    ).fetchone()[0]
    return {
        "id": task["id"],
        "team_id": task["team_id"],
        "title": task["title"],
        "description": task["description"],
        "status": task["status"],
        "creator": person(con, task["creator_id"]),
        "assignee": person(con, task["assignee_id"]),
        "waits_for": task["waits_for"],
        "due_at": clock.iso(task["due_at"]),
        "comments": comments,
        "created_at": clock.iso(task["created_at"]),
        "changed_at": clock.iso(task["changed_at"]),
    }


def check_assignee(con, team_id: int, user_id: int | None) -> None:
    if user_id is None:
        return
    member = find_member(con, team_id, user_id)
    if member is None or member["role"] not in WORKERS:
        raise HTTPException(422, "Choose a member of the team who is not a guest")


def check_waits_for(con, team_id: int, task_id: int | None, other_id: int | None) -> None:
    """The other task must be in the same team, and tasks cannot wait in a circle."""
    while other_id is not None:
        if other_id == task_id:
            raise HTTPException(422, "Tasks cannot wait for each other in a circle")
        other = con.execute(
            "SELECT waits_for FROM tasks WHERE id = ? AND team_id = ?", (other_id, team_id)
        ).fetchone()
        if other is None:
            raise HTTPException(422, "The task to wait for is not in this team")
        other_id = other["waits_for"]


def check_can_finish(con, waits_for: int | None) -> None:
    if waits_for is not None and find_task(con, waits_for)["status"] != "done":
        raise HTTPException(409, "This task waits for another task that is not done")


def check_can_reopen(con, task_id: int) -> None:
    """A done task may only wait for a done task, so the waiting task must be reopened first."""
    waiting = con.execute(
        "SELECT id FROM tasks WHERE waits_for = ? AND status = 'done' ORDER BY id", (task_id,)
    ).fetchone()
    if waiting is not None:
        raise HTTPException(
            409, f"Task {waiting['id']} waits for this task and is done. Reopen that task first"
        )


@router.get("/teams/{team_id}/tasks")
def team_tasks(
    team_id: Id,
    db: Db,
    user: User,
    status: Status | None = None,
    mine: bool = False,
    overdue: bool = False,
):
    where, values = ["team_id = ?"], [team_id]
    if status is not None:
        where.append("status = ?")
        values.append(status)
    if mine:
        where.append("assignee_id = ?")
        values.append(user["id"])
    if overdue:
        where.append("due_at < ? AND status != 'done'")
        values.append(clock.now())
    with db.read() as con:
        require_member(con, team_id, user)
        rows = con.execute(
            f"SELECT * FROM tasks WHERE {' AND '.join(where)} "
            "ORDER BY due_at IS NULL, due_at, id",
            values,
        ).fetchall()
        return [task_json(con, row) for row in rows]


@router.post("/teams/{team_id}/tasks", status_code=201)
def add_task(team_id: Id, body: NewTask, db: Db, user: User):
    now = clock.now()
    with db.write() as con:
        require_member(con, team_id, user, WORKERS)
        check_assignee(con, team_id, body.assignee_id)
        check_waits_for(con, team_id, None, body.waits_for)
        task_id = con.execute(
            "INSERT INTO tasks (team_id, creator_id, assignee_id, waits_for, title, "
            "description, due_at, created_at, changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                team_id,
                user["id"],
                body.assignee_id,
                body.waits_for,
                body.title,
                body.description,
                body.due_at,
                now,
                now,
            ),
        ).lastrowid
        activity.record(con, team_id, user["id"], f"added task {task_id}")
        return task_json(con, find_task(con, task_id))


@router.get("/tasks/{task_id}")
def one_task(task_id: Id, db: Db, user: User):
    with db.read() as con:
        task = find_task(con, task_id)
        require_member(con, task["team_id"], user)
        return task_json(con, task)


@router.patch("/tasks/{task_id}")
def change_task(task_id: Id, body: TaskChange, db: Db, user: User):
    changes = {
        name: value
        for name, value in body.model_dump(exclude_unset=True).items()
        if value is not None or name in CLEARABLE
    }
    with db.write() as con:
        old = find_task(con, task_id)
        require_task_editor(con, old, user)
        new = {**dict(old), **changes}
        if "assignee_id" in changes:
            check_assignee(con, old["team_id"], new["assignee_id"])
        if "waits_for" in changes:
            check_waits_for(con, old["team_id"], task_id, new["waits_for"])
        if new["status"] == "done" and (old["status"] != "done" or "waits_for" in changes):
            check_can_finish(con, new["waits_for"])
        if old["status"] == "done" and new["status"] != "done":
            check_can_reopen(con, task_id)
        con.execute(
            "UPDATE tasks SET title = ?, description = ?, status = ?, assignee_id = ?, "
            "waits_for = ?, due_at = ?, changed_at = ? WHERE id = ?",
            (
                new["title"],
                new["description"],
                new["status"],
                new["assignee_id"],
                new["waits_for"],
                new["due_at"],
                clock.now(),
                task_id,
            ),
        )
        if new["status"] != old["status"]:
            action = f"moved task {task_id} to {new['status']}"
        else:
            action = f"changed task {task_id}"
        activity.record(con, old["team_id"], user["id"], action)
        return task_json(con, find_task(con, task_id))


@router.delete("/tasks/{task_id}", status_code=204)
def remove_task(task_id: Id, db: Db, user: User):
    """Managers and the person who created a task can delete it, with its comments."""
    with db.write() as con:
        task = find_task(con, task_id)
        me = require_member(con, task["team_id"], user, WORKERS)
        if me["role"] not in MANAGERS and task["creator_id"] != user["id"]:
            raise HTTPException(403, NOT_ALLOWED)
        con.execute("UPDATE tasks SET waits_for = NULL WHERE waits_for = ?", (task_id,))
        con.execute("DELETE FROM comments WHERE task_id = ?", (task_id,))
        con.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        activity.record(con, task["team_id"], user["id"], f"deleted task {task_id}")
    return Response(status_code=204)
