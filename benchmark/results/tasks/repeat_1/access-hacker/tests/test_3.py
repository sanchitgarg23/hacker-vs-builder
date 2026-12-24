"""An admin can take the admin role away from another admin.

Harmed: the other admins and the owner. Any admin can demote every other admin, and can then
also remove them, although only the owner may do either.
Cause: change_role() in app/teams.py only checks the new role (body.role == "admin"). It
never checks whether the target is an admin, as remove_member() does.
"""


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_admin_cannot_demote_another_admin(client, new_user):
    owner = new_user("owner@example.com", "password-1")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()
    url = f"/api/teams/{team['id']}"
    people = {}
    for email in ("first@example.com", "second@example.com"):
        people[email] = new_user(email, "password-2")
        invitation = need(
            client.post(
                url + "/invitations", headers=owner, json={"email": email, "role": "admin"}
            ),
            201,
        ).json()
        need(client.post(f"/api/invitations/{invitation['id']}/accept", headers=people[email]), 200)

    def second():
        members = need(client.get(url, headers=owner), 200).json()["members"]
        return next(m for m in members if m["email"] == "second@example.com")

    before = second()
    if before["role"] != "admin":
        raise RuntimeError("The second person is not an admin")

    client.patch(
        f"{url}/members/{before['id']}",
        headers=people["first@example.com"],
        json={"role": "member"},
    )

    assert second()["role"] == "admin", "An admin demoted another admin"
