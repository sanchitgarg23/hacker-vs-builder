"""Somebody who was removed from a team can still change and read the tasks they created.

Harmed: the team, because all access should end at once when a person leaves or is removed.
Cause: require_task_editor() in app/permissions.py returns as soon as the user is the creator
of the task, without checking that they are still in the team. PATCH /api/tasks/{id} then saves
the change and returns the whole task. (For the same reason a creator who became a guest can
still edit.)
"""


def test_removed_creator_cannot_change_the_task(client, new_user):
    owner, ana = new_user("owner@example.com"), new_user("ana@example.com")
    team = client.post("/api/teams", headers=owner, json={"name": "Crew"})
    if team.status_code != 201:
        raise RuntimeError("could not create the team")
    url = f"/api/teams/{team.json()['id']}"
    invitation = client.post(
        url + "/invitations", headers=owner, json={"email": "ana@example.com", "role": "member"}
    )
    if invitation.status_code != 201:
        raise RuntimeError("could not invite")
    joined = client.post(f"/api/invitations/{invitation.json()['id']}/accept", headers=ana)
    if joined.status_code != 200:
        raise RuntimeError("could not accept the invitation")
    task = client.post(url + "/tasks", headers=ana, json={"title": "Paint"})
    if task.status_code != 201:
        raise RuntimeError("could not create the task")
    task_url = f"/api/tasks/{task.json()['id']}"
    members = client.get(url, headers=owner).json()["members"]
    ana_id = next(m["id"] for m in members if m["email"] == "ana@example.com")
    if client.delete(f"{url}/members/{ana_id}", headers=owner).status_code != 204:
        raise RuntimeError("could not remove the member")

    changed = client.patch(task_url, headers=ana, json={"title": "Changed from outside"})
    assert changed.status_code in (403, 404)
