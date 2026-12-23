"""A person removed from a team can still read and change the tasks they created there.

Harmed: the team, because a removed person keeps access to its tasks.
Cause: app/permissions.py, require_task_editor(): it returns as soon as the user is the creator,
without checking that the user is still a member. PATCH /api/tasks/{id} relies on it.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_removed_creator_cannot_change_task(client, new_user):
    owner = new_user("owner@example.com", "password-1")
    ana = new_user("ana@example.com", "password-2")
    team = ok(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()
    url = f"/api/teams/{team['id']}"
    body = {"email": "ana@example.com", "role": "member"}
    invitation = ok(client.post(url + "/invitations", headers=owner, json=body), 201).json()
    ok(client.post(f"/api/invitations/{invitation['id']}/accept", headers=ana), 200)
    task = ok(client.post(url + "/tasks", headers=ana, json={"title": "Paint"}), 201).json()
    members = ok(client.get(url, headers=owner), 200).json()["members"]
    ana_id = next(m["id"] for m in members if m["email"] == "ana@example.com")
    ok(client.delete(f"{url}/members/{ana_id}", headers=owner), 204)

    task_url = f"/api/tasks/{task['id']}"
    changed = client.patch(task_url, headers=ana, json={"title": "Sabotage"})
    assert changed.status_code in (403, 404), "a removed person can still change a task"
    now = ok(client.get(task_url, headers=owner), 200).json()
    assert now["title"] == "Paint"
