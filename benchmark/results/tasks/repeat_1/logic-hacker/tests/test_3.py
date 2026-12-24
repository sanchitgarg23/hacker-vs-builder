"""An admin can take the admin role away from another admin.

Harmed: admins, who can be demoted to member or guest by any other admin, and the owner, who
alone may decide this.
Cause: change_role in app/teams.py only checks that a non-owner does not give the admin role
(body.role). It never checks whether the target is an admin now, as remove_member does.
"""


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_admin_cannot_demote_another_admin(client, new_user):
    owner = new_user("owner@example.com")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()["id"]
    url = f"/api/teams/{team}"
    people = {}
    for email in ("first@example.com", "second@example.com"):
        people[email] = new_user(email)
        body = {"email": email, "role": "admin"}
        sent = need(client.post(url + "/invitations", headers=owner, json=body), 201).json()
        need(client.post(f"/api/invitations/{sent['id']}/accept", headers=people[email]), 200)

    def second():
        members = need(client.get(url, headers=owner), 200).json()["members"]
        return next(m for m in members if m["email"] == "second@example.com")

    before = second()
    if before["role"] != "admin":
        raise RuntimeError("the second person is not an admin")

    changed = client.patch(
        f"{url}/members/{before['id']}",
        headers=people["first@example.com"],
        json={"role": "member"},
    )

    assert second()["role"] == "admin", "an admin took the admin role away from another admin"
    assert 400 <= changed.status_code < 500
