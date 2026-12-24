"""A member who was made a guest can still edit the tasks they created.

Harmed: the team. A manager limits somebody to reading and commenting, but that person can still
rewrite tasks, change their status and assign them to people.
Cause: require_task_editor in app/permissions.py returns for the task's creator without looking at
their role. A check of membership alone would not fix this; the role must be a working role, as in
remove_task.
"""


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_guest_cannot_edit_task_created_earlier(client, new_user):
    owner, ana = new_user("owner@example.com"), new_user("ana@example.com")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()["id"]
    url = f"/api/teams/{team}"
    body = {"email": "ana@example.com", "role": "member"}
    invitation = need(client.post(url + "/invitations", headers=owner, json=body), 201).json()["id"]
    need(client.post(f"/api/invitations/{invitation}/accept", headers=ana), 200)
    task = need(client.post(url + "/tasks", headers=ana, json={"title": "Paint"}), 201).json()
    member_url = f"{url}/members/{task['creator']['id']}"
    need(client.patch(member_url, headers=owner, json={"role": "guest"}), 200)
    if need(client.get(url, headers=ana), 200).json()["my_role"] != "guest":
        raise RuntimeError("the member did not become a guest")

    task_url = f"/api/tasks/{task['id']}"
    changed = client.patch(task_url, headers=ana, json={"title": "Changed by a guest"})
    now = need(client.get(task_url, headers=owner), 200).json()

    assert changed.status_code in (403, 404), "a guest could edit a task"
    assert now["title"] == "Paint"
