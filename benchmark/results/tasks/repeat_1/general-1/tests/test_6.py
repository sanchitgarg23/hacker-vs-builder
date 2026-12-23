"""The team summary counts finished tasks as overdue.

Harmed: everybody in the team, who sees late work that is already done.
Cause: app/summary.py, team_summary(): SUM(due_at < ?) does not look at the status, while the
overdue filter in app/tasks.py correctly leaves out done tasks.
"""
from datetime import datetime, timedelta, timezone


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_done_task_is_not_overdue_in_summary(client, new_user):
    owner = new_user("owner@example.com", "password-1")
    team = ok(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201)
    url = f"/api/teams/{team['id']}"
    due = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    task = ok(
        client.post(url + "/tasks", headers=owner, json={"title": "Paint", "due_at": due}), 201
    )
    done = ok(
        client.patch(f"/api/tasks/{task['id']}", headers=owner, json={"status": "done"}), 200
    )
    if done["status"] != "done":
        raise RuntimeError("the task is not done")

    summary = ok(client.get(url + "/summary", headers=owner), 200)
    assert summary["overdue"] == 0, "a done task is counted as overdue"
