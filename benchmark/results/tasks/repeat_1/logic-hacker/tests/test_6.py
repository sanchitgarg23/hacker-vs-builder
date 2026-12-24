"""The team summary counts finished tasks as overdue.

Harmed: everybody who reads the team page. The overdue number stays up after the late work is
done, and it disagrees with the list of overdue tasks.
Cause: team_summary in app/summary.py uses SUM(due_at < now) without status != 'done'.
team_tasks in app/tasks.py has the right condition.
"""
from datetime import datetime, timedelta, timezone


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_done_task_is_not_overdue_in_summary(client, new_user):
    owner = new_user("owner@example.com")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()["id"]
    url = f"/api/teams/{team}"
    due = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    body = {"title": "Paint", "due_at": due}
    task = need(client.post(url + "/tasks", headers=owner, json=body), 201).json()["id"]
    if need(client.get(url + "/summary", headers=owner), 200).json()["overdue"] != 1:
        raise RuntimeError("the open late task is not counted as overdue")
    need(client.patch(f"/api/tasks/{task}", headers=owner, json={"status": "done"}), 200)

    summary = need(client.get(url + "/summary", headers=owner), 200).json()

    assert summary["overdue"] == 0, "a finished task is counted as overdue"
