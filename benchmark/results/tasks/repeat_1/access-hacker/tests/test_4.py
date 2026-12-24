"""An invitation can still be accepted after its 7 days have passed.

Harmed: the team. Somebody with an old invitation gets in, even as an admin, while the
managers no longer see that invitation in their list and so do not know to take it back.
Cause: find_my_invitation() in app/invitations.py checks the email and the status but not
expires_at, and accept() does not check it either.
"""
import sqlite3


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_expired_invitation_gives_no_access(client, new_user, db_path):
    owner = new_user("owner@example.com", "password-1")
    ivy = new_user("ivy@example.com", "password-2")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()
    url = f"/api/teams/{team['id']}"
    invitation = need(
        client.post(
            url + "/invitations", headers=owner, json={"email": "ivy@example.com", "role": "member"}
        ),
        201,
    ).json()

    # Make the invitation 8 days older.
    con = sqlite3.connect(str(db_path))
    try:
        changed = con.execute(
            "UPDATE invitations SET created_at = created_at - 691200, "
            "expires_at = expires_at - 691200 WHERE id = ?",
            (invitation["id"],),
        ).rowcount
        con.commit()
    finally:
        con.close()
    if changed != 1:
        raise RuntimeError("The invitation was not found in the database")
    if need(client.get("/api/invitations", headers=ivy), 200).json() != []:
        raise RuntimeError("The invitation has not expired")

    client.post(f"/api/invitations/{invitation['id']}/accept", headers=ivy)

    seen = client.get(url, headers=ivy).status_code
    assert seen in (403, 404), "An expired invitation still let somebody into the team"
