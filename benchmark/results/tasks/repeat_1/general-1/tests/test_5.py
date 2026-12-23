"""A member who was made a guest can still edit the tasks they created.

Harmed: the team, because a guest may only read and comment.
Cause: app/permissions.py, require_task_editor(): the creator is let through before any role is
looked at. A fix that only checks membership (see test_2) would leave this problem open.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_guest_cannot_edit_task_created_earlier(client, new_user):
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
    ok(client.patch(f"{url}/members/{ana_id}", headers=owner, json={"role": "guest"}), 200)
    if ok(client.get(url, headers=ana), 200).json()["my_role"] != "guest":
        raise RuntimeError("the member did not become a guest")

    task_url = f"/api/tasks/{task['id']}"
    changed = client.patch(task_url, headers=ana, json={"title": "Changed by a guest"})
    assert changed.status_code in (403, 404), "a guest can edit a task"
    now = ok(client.get(task_url, headers=owner), 200).json()
    assert now["title"] == "Paint"
