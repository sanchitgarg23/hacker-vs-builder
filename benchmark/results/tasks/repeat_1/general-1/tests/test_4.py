"""An invitation can still be accepted after its 7 days have passed.

Harmed: the team, because somebody can join with an old invitation that managers no longer see.
Cause: app/invitations.py, find_my_invitation(), used by accept(): it checks the email and the
status but never expires_at. Only the lists hide expired invitations.
"""
import sqlite3
import time


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_expired_invitation_cannot_be_accepted(client, new_user, db_path):
    owner = new_user("owner@example.com", "password-1")
    ivy = new_user("ivy@example.com", "password-2")
    team = ok(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()
    url = f"/api/teams/{team['id']}"
    body = {"email": "ivy@example.com", "role": "member"}
    invitation = ok(client.post(url + "/invitations", headers=owner, json=body), 201).json()

    day = 24 * 3600
    now = int(time.time())
    con = sqlite3.connect(str(db_path))
    try:
        changed = con.execute(
            "UPDATE invitations SET created_at = ?, expires_at = ? WHERE id = ?",
            (now - 9 * day, now - 2 * day, invitation["id"]),
        ).rowcount
        con.commit()
    finally:
        con.close()
    if changed != 1:
        raise RuntimeError("the invitation was not made older")

    answer = client.post(f"/api/invitations/{invitation['id']}/accept", headers=ivy)
    assert 400 <= answer.status_code < 500, "an expired invitation was accepted"
    members = ok(client.get(url, headers=owner), 200).json()["members"]
    assert "ivy@example.com" not in [m["email"] for m in members]
