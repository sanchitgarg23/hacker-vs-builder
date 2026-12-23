"""The team summary counts finished tasks as overdue.

Every team is harmed: the overdue number on the team page is too high.
Cause: team_summary in app/summary.py counts due_at < now without excluding status 'done'.
"""


def test_done_task_is_not_overdue_in_summary(client, new_user):
    owner = new_user()
    team = client.post("/api/teams", json={"name": "Team"}, headers=owner)
    if team.status_code != 201:
        raise RuntimeError(team.text)
    team_url = f"/api/teams/{team.json()['id']}"
    task = client.post(
        f"{team_url}/tasks",
        json={"title": "Old", "due_at": "2020-01-01T12:00:00Z"},
        headers=owner,
    )
    if task.status_code != 201:
        raise RuntimeError(task.text)
    done = client.patch(f"/api/tasks/{task.json()['id']}", json={"status": "done"}, headers=owner)
    if done.status_code != 200:
        raise RuntimeError(done.text)

    summary = client.get(f"{team_url}/summary", headers=owner)
    if summary.status_code != 200:
        raise RuntimeError(summary.text)
    assert summary.json()["overdue"] == 0
