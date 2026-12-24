"""An invitation can still be accepted after its 7 days are over.

Harmed: the team. Somebody with an old invitation can join, even as an admin, and managers cannot
see the danger because expired invitations are hidden from their list.
Cause: find_my_invitation in app/invitations.py, used by accept, checks the email and the status
but never expires_at.
"""
import sqlite3
import time

DAY = 24 * 3600


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_expired_invitation_cannot_be_accepted(client, new_user, db_path):
    owner, ivy = new_user("owner@example.com"), new_user("ivy@example.com")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()["id"]
    url = f"/api/teams/{team}"
    body = {"email": "ivy@example.com", "role": "member"}
    invitation = need(client.post(url + "/invitations", headers=owner, json=body), 201).json()["id"]

    # Make the invitation 8 days old, so it ended one day ago.
    now = int(time.time())
    con = sqlite3.connect(str(db_path))
    try:
        updated = con.execute(
            "UPDATE invitations SET created_at = ?, expires_at = ? WHERE id = ?",
            (now - 8 * DAY, now - DAY, invitation),
        ).rowcount
        con.commit()
    finally:
        con.close()
    if updated != 1:
        raise RuntimeError("could not make the invitation old")

    accepted = client.post(f"/api/invitations/{invitation}/accept", headers=ivy)
    teams = need(client.get("/api/teams", headers=ivy), 200).json()

    assert 400 <= accepted.status_code < 500, "an expired invitation was accepted"
    assert teams == []
