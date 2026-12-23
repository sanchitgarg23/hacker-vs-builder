"""An invitation can still be accepted after its 7 days are over.

The team is harmed: somebody can join, even as admin, with an invitation that no longer shows.
Cause: find_my_invitation and accept in app/invitations.py never check expires_at.
"""
import sqlite3


def test_expired_invitation_cannot_be_accepted(client, new_user, db_path):
    owner = new_user("owner@example.com", "password123")
    late = new_user("late@example.com", "password123")
    team = client.post("/api/teams", json={"name": "Team"}, headers=owner)
    if team.status_code != 201:
        raise RuntimeError(team.text)
    team_id = team.json()["id"]
    invitation = client.post(
        f"/api/teams/{team_id}/invitations", json={"email": "late@example.com"}, headers=owner
    )
    if invitation.status_code != 201:
        raise RuntimeError(invitation.text)
    con = sqlite3.connect(db_path)
    with con:
        # Move the invitation eight days into the past.
        changed = con.execute(
            "UPDATE invitations SET created_at = created_at - 691200, "
            "expires_at = expires_at - 691200"
        ).rowcount
    con.close()
    if changed != 1:
        raise RuntimeError("could not age the invitation")

    accepted = client.post(f"/api/invitations/{invitation.json()['id']}/accept", headers=late)
    assert accepted.status_code in (403, 404, 409, 410)
