"""An invitation can still be accepted after its 7 days are over.

Harmed: owners and admins, who rely on old invitations ending. The expired invitation is no
longer in their list, but the person can still join, for example from a page left open.
Cause: find_my_invitation() in app/invitations.py checks the email and the status, but never
expires_at, and accept() does not check it either.
"""
import sqlite3
import time


def test_expired_invitation_cannot_be_accepted(client, new_user, db_path):
    owner, ivy = new_user("owner@example.com"), new_user("ivy@example.com")
    team = client.post("/api/teams", headers=owner, json={"name": "Crew"})
    if team.status_code != 201:
        raise RuntimeError("could not create the team")
    invitation = client.post(
        f"/api/teams/{team.json()['id']}/invitations",
        headers=owner,
        json={"email": "ivy@example.com", "role": "member"},
    )
    if invitation.status_code != 201:
        raise RuntimeError("could not invite")
    invitation_id = invitation.json()["id"]

    # The invitation was made 8 days ago, so it ended yesterday.
    day, now = 24 * 3600, int(time.time())
    con = sqlite3.connect(str(db_path))
    try:
        count = con.execute(
            "UPDATE invitations SET created_at = ?, expires_at = ? WHERE id = ?",
            (now - 8 * day, now - day, invitation_id),
        ).rowcount
        con.commit()
    finally:
        con.close()
    if count != 1:
        raise RuntimeError("could not make the invitation older")

    client.post(f"/api/invitations/{invitation_id}/accept", headers=ivy)
    teams = client.get("/api/teams", headers=ivy)
    if teams.status_code != 200:
        raise RuntimeError("could not list the teams")
    assert teams.json() == [], "the person joined with an expired invitation"
