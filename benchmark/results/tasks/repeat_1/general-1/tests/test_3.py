"""An admin can take the admin role away from another admin.

Harmed: admins, who can be demoted by a fellow admin, and the owner, who alone may decide this.
Cause: app/teams.py, change_role(): it only stops a non-owner when the new role is "admin" and
never checks that the target is an admin now. remove_member() does have that check.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_admin_cannot_demote_another_admin(client, new_user):
    owner = new_user("owner@example.com", "password-1")
    team = ok(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()
    url = f"/api/teams/{team['id']}"
    people = {}
    for email in ("first@example.com", "second@example.com"):
        people[email] = new_user(email, "password-2")
        body = {"email": email, "role": "admin"}
        invitation = ok(client.post(url + "/invitations", headers=owner, json=body), 201).json()
        ok(client.post(f"/api/invitations/{invitation['id']}/accept", headers=people[email]), 200)

    def second():
        members = ok(client.get(url, headers=owner), 200).json()["members"]
        return next(m for m in members if m["email"] == "second@example.com")

    if second()["role"] != "admin":
        raise RuntimeError("the second person is not an admin")

    answer = client.patch(
        f"{url}/members/{second()['id']}",
        headers=people["first@example.com"],
        json={"role": "guest"},
    )
    assert 400 <= answer.status_code < 500, "an admin can demote another admin"
    assert second()["role"] == "admin"
