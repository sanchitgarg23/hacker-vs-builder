"""An admin can take the admin role away from another admin.

Harmed: admins, who can lose their role through another admin, although only the owner may do
that. The page even offers the "Make member" button for it.
Cause: change_role() in app/teams.py only refuses a non-owner when the new role is "admin". It
does not look at the present role of the target, as remove_member() does.
"""


def test_admin_cannot_demote_another_admin(client, new_user):
    owner = new_user("owner@example.com")
    team = client.post("/api/teams", headers=owner, json={"name": "Crew"})
    if team.status_code != 201:
        raise RuntimeError("could not create the team")
    url = f"/api/teams/{team.json()['id']}"
    admins = {}
    for email in ("first@example.com", "second@example.com"):
        admins[email] = new_user(email)
        invitation = client.post(
            url + "/invitations", headers=owner, json={"email": email, "role": "admin"}
        )
        if invitation.status_code != 201:
            raise RuntimeError("could not invite")
        joined = client.post(
            f"/api/invitations/{invitation.json()['id']}/accept", headers=admins[email]
        )
        if joined.status_code != 200:
            raise RuntimeError("could not accept the invitation")

    def second():
        members = client.get(url, headers=owner).json()["members"]
        return next(m for m in members if m["email"] == "second@example.com")

    before = second()
    if before["role"] != "admin":
        raise RuntimeError("the second person is not an admin")

    client.patch(
        f"{url}/members/{before['id']}",
        headers=admins["first@example.com"],
        json={"role": "member"},
    )
    assert second()["role"] == "admin"
