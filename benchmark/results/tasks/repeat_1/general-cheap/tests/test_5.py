"""A member who was made a guest can still change tasks they created.

The team is harmed: guests may only read and comment.
Cause: require_task_editor in app/permissions.py lets the creator through without looking at the role.
"""


def test_guest_cannot_edit_own_old_task(client, new_user):
    owner = new_user("owner@example.com", "password123")
    member = new_user("member@example.com", "password123")
    team = client.post("/api/teams", json={"name": "Team"}, headers=owner)
    if team.status_code != 201:
        raise RuntimeError(team.text)
    team_url = f"/api/teams/{team.json()['id']}"
    invitation = client.post(
        f"{team_url}/invitations", json={"email": "member@example.com"}, headers=owner
    )
    if invitation.status_code != 201:
        raise RuntimeError(invitation.text)
    joined = client.post(f"/api/invitations/{invitation.json()['id']}/accept", headers=member)
    if joined.status_code != 200:
        raise RuntimeError(joined.text)
    task = client.post(f"{team_url}/tasks", json={"title": "Original"}, headers=member)
    if task.status_code != 201:
        raise RuntimeError(task.text)
    people = client.get(team_url, headers=owner).json()["members"]
    member_id = next(p["id"] for p in people if p["email"] == "member@example.com")
    demoted = client.patch(
        f"{team_url}/members/{member_id}", json={"role": "guest"}, headers=owner
    )
    if demoted.status_code != 200:
        raise RuntimeError(demoted.text)

    changed = client.patch(
        f"/api/tasks/{task.json()['id']}", json={"title": "Changed"}, headers=member
    )
    assert changed.status_code in (403, 404)
