"""An admin can take the admin role away from another admin.

Admins and the owner are harmed: only the owner may do this.
Cause: change_role in app/teams.py only stops non-owners from granting admin, not from removing it.
"""


def test_admin_cannot_demote_admin(client, new_user):
    owner = new_user("owner@example.com", "password123")
    first = new_user("first@example.com", "password123")
    second = new_user("second@example.com", "password123")
    team = client.post("/api/teams", json={"name": "Team"}, headers=owner)
    if team.status_code != 201:
        raise RuntimeError(team.text)
    team_url = f"/api/teams/{team.json()['id']}"
    for email, headers in (("first@example.com", first), ("second@example.com", second)):
        invitation = client.post(
            f"{team_url}/invitations", json={"email": email, "role": "admin"}, headers=owner
        )
        if invitation.status_code != 201:
            raise RuntimeError(invitation.text)
        joined = client.post(f"/api/invitations/{invitation.json()['id']}/accept", headers=headers)
        if joined.status_code != 200:
            raise RuntimeError(joined.text)
    people = client.get(team_url, headers=owner).json()["members"]
    second_id = next(p["id"] for p in people if p["email"] == "second@example.com")

    client.patch(f"{team_url}/members/{second_id}", json={"role": "guest"}, headers=first)

    people = client.get(team_url, headers=owner).json()["members"]
    assert next(p["role"] for p in people if p["id"] == second_id) == "admin"
