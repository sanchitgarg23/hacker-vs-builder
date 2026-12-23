"""Any trainer can read the roster of another trainer's class, with phones and health notes.

Harmed: members. Their private phone number and health notes are visible to trainers
whose classes they never booked.
Cause: roster() in app/classes.py only calls require_role(user, "trainer", "manager")
and not require_class_staff(user, gym_class), so it never checks who runs the class.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role

NOTES = "Asthma-private-note"


def test_roster_is_closed_to_other_trainers(client, new_user, db_path):
    owner = new_user("owner@example.com", "correct horse")
    other = new_user("other@example.com", "correct horse")
    set_role(db_path, "owner@example.com", "trainer")
    set_role(db_path, "other@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    added = client.post(
        "/api/classes",
        headers=owner,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
    )
    if added.status_code != 201:
        raise RuntimeError(f"could not add a class: {added.text}")
    class_id = added.json()["id"]

    guest = new_user("mia@example.com", "correct horse")
    saved = client.patch("/api/me", headers=guest, json={"health_notes": NOTES})
    bought = client.post("/api/memberships", headers=guest, json={"plan": "basic"})
    booked = client.post("/api/bookings", headers=guest, json={"class_id": class_id})
    if (saved.status_code, bought.status_code, booked.status_code) != (200, 201, 201):
        raise RuntimeError("could not prepare the guest")

    url = f"/api/classes/{class_id}/roster"
    allowed = client.get(url, headers=owner)
    if allowed.status_code != 200 or NOTES not in allowed.text:
        raise RuntimeError(f"the class's own trainer cannot read the roster: {allowed.text}")

    seen = client.get(url, headers=other)
    assert NOTES not in seen.text, "another trainer can read the member's health notes"
    assert seen.status_code in (403, 404)
