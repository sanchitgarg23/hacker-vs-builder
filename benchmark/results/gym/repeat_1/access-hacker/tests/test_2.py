"""Any trainer can read the roster of another trainer's class, with private member details.

Harmed: members, whose phone numbers and health notes are shown to trainers whose classes
they never booked.
Cause: roster() in app/classes.py only calls require_role(user, "trainer", "manager"). It does
not call require_class_staff(), so it never checks that the trainer runs this class.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role

PHONE = "555 0199 333"
NOTES = "Private-asthma-note"


def test_roster_is_closed_to_other_trainers(client, new_user, db_path):
    owner = new_user("owner@example.com", "owner password")
    other = new_user("other@example.com", "other password")
    set_role(db_path, "owner@example.com", "trainer")
    set_role(db_path, "other@example.com", "trainer")
    starts_at = (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
    added = client.post(
        "/api/classes",
        headers=owner,
        json={
            "title": "Yoga",
            "room": "studio",
            "starts_at": starts_at,
            "minutes": 60,
            "capacity": 5,
        },
    )
    if added.status_code != 201:
        raise RuntimeError(f"could not add the class: {added.text}")
    class_id = added.json()["id"]

    guest = new_user("mia@example.com", "guest password")
    saved = client.patch("/api/me", headers=guest, json={"phone": PHONE, "health_notes": NOTES})
    if saved.status_code != 200:
        raise RuntimeError(f"could not save the profile: {saved.text}")
    bought = client.post("/api/memberships", headers=guest, json={"plan": "basic"})
    if bought.status_code != 201:
        raise RuntimeError(f"could not buy a membership: {bought.text}")
    booked = client.post("/api/bookings", headers=guest, json={"class_id": class_id})
    if booked.status_code != 201:
        raise RuntimeError(f"could not book the class: {booked.text}")

    url = f"/api/classes/{class_id}/roster"
    allowed = client.get(url, headers=owner)
    if allowed.status_code != 200 or NOTES not in allowed.text:
        raise RuntimeError(f"the trainer of the class cannot see the roster: {allowed.text}")

    seen = client.get(url, headers=other)
    assert seen.status_code in (403, 404), (
        f"another trainer got status {seen.status_code} and this roster: {seen.text}"
    )
