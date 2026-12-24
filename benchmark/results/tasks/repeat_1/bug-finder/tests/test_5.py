"""The team summary counts finished tasks as overdue.

Harmed: everybody who reads the team page. The overdue number never goes down when late work is
finished, and it disagrees with the overdue filter of the task list.
Cause: team_summary() in app/summary.py uses SUM(due_at < ?) without status != 'done', unlike
team_tasks() in app/tasks.py.
"""
from datetime import datetime, timedelta, timezone


def test_done_task_is_not_overdue_in_the_summary(client, new_user):
    owner = new_user("owner@example.com")
    team = client.post("/api/teams", headers=owner, json={"name": "Crew"})
    if team.status_code != 201:
        raise RuntimeError("could not create the team")
    url = f"/api/teams/{team.json()['id']}"
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    task = client.post(url + "/tasks", headers=owner, json={"title": "Paint", "due_at": yesterday})
    if task.status_code != 201:
        raise RuntimeError("could not create the task")
    done = client.patch(
        f"/api/tasks/{task.json()['id']}", headers=owner, json={"status": "done"}
    )
    if done.status_code != 200 or done.json()["status"] != "done":
        raise RuntimeError("could not finish the task")

    summary = client.get(url + "/summary", headers=owner)
    if summary.status_code != 200:
        raise RuntimeError("could not read the summary")
    assert summary.json()["overdue"] == 0
