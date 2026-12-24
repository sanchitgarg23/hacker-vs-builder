"""A person removed from a team can still read and change the tasks they created there.

Harmed: the whole team. A removed person can rewrite tasks, mark them done or reassign them, and
the PATCH response shows them the current task, although all access must end at once.
Cause: require_task_editor in app/permissions.py returns for the task's creator before it checks
that this person is still a member of the team. change_task in app/tasks.py has no other check.
"""


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_removed_creator_cannot_change_task(client, new_user):
    owner, ana = new_user("owner@example.com"), new_user("ana@example.com")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()["id"]
    url = f"/api/teams/{team}"
    body = {"email": "ana@example.com", "role": "member"}
    invitation = need(client.post(url + "/invitations", headers=owner, json=body), 201).json()["id"]
    need(client.post(f"/api/invitations/{invitation}/accept", headers=ana), 200)
    task = need(client.post(url + "/tasks", headers=ana, json={"title": "Paint"}), 201).json()
    need(client.delete(f"{url}/members/{task['creator']['id']}", headers=owner), 204)

    task_url = f"/api/tasks/{task['id']}"
    changed = client.patch(task_url, headers=ana, json={"title": "Hacked", "status": "done"})
    now = need(client.get(task_url, headers=owner), 200).json()

    assert changed.status_code in (403, 404), "a removed person could change a task of the team"
    assert (now["title"], now["status"]) == ("Paint", "todo")
