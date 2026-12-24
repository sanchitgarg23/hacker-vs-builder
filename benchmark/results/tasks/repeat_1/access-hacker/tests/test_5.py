"""A member who was made a guest can still edit the tasks they created.

Harmed: the team. Its managers made this person a guest, who can only read and comment, but
the person can still change titles, status, dates and assignees.
Cause: require_task_editor() in app/permissions.py returns early for the creator without
looking at their role. A check of membership alone would not solve this.
"""


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_guest_cannot_edit_task_they_created(client, new_user):
    owner = new_user("owner@example.com", "password-1")
    ana = new_user("ana@example.com", "password-2")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()
    url = f"/api/teams/{team['id']}"
    invitation = need(
        client.post(
            url + "/invitations", headers=owner, json={"email": "ana@example.com", "role": "member"}
        ),
        201,
    ).json()
    need(client.post(f"/api/invitations/{invitation['id']}/accept", headers=ana), 200)
    task = need(client.post(url + "/tasks", headers=ana, json={"title": "Paint"}), 201).json()
    members = need(client.get(url, headers=owner), 200).json()["members"]
    ana_id = next(m["id"] for m in members if m["email"] == "ana@example.com")
    need(client.patch(f"{url}/members/{ana_id}", headers=owner, json={"role": "guest"}), 200)
    if need(client.get(url, headers=ana), 200).json()["my_role"] != "guest":
        raise RuntimeError("Ana is not a guest")

    client.patch(f"/api/tasks/{task['id']}", headers=ana, json={"title": "Changed by a guest"})

    now = need(client.get(f"/api/tasks/{task['id']}", headers=owner), 200).json()
    assert now["title"] == "Paint", "A guest edited a task"
