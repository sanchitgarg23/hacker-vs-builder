"""How a team is doing."""
from fastapi import APIRouter

from . import clock
from .accounts import User
from .db import Db
from .fields import Id
from .permissions import require_member

router = APIRouter(prefix="/api")


@router.get("/teams/{team_id}/summary")
def team_summary(team_id: Id, db: Db, user: User):
    """Tasks by status, tasks that are late, and open tasks for each member."""
    with db.read() as con:
        require_member(con, team_id, user)
        counts = con.execute(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(status = 'todo'), 0) AS todo, "
            "COALESCE(SUM(status = 'doing'), 0) AS doing, "
            "COALESCE(SUM(status = 'done'), 0) AS done, "
            "COALESCE(SUM(due_at < ? AND status != 'done'), 0) AS overdue "
            "FROM tasks WHERE team_id = ?",
            (clock.now(), team_id),
        ).fetchone()
        workload = con.execute(
            "SELECT users.id, users.name, COUNT(tasks.id) AS open_tasks FROM members "
            "JOIN users ON users.id = members.user_id "
            "LEFT JOIN tasks ON tasks.team_id = members.team_id "
            "AND tasks.assignee_id = members.user_id AND tasks.status != 'done' "
            "WHERE members.team_id = ? AND members.role != 'guest' "
            "GROUP BY users.id ORDER BY open_tasks DESC, users.name, users.id",
            (team_id,),
        ).fetchall()
        return {**dict(counts), "workload": [dict(row) for row in workload]}
