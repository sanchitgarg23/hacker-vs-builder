"""Any trainer can read the roster of another trainer's class, with phones and health notes.

Harmed: members. Their phone number and health notes go to trainers whose class they never booked.
Cause: roster() in app/classes.py only calls require_role(user, "trainer", "manager") and does not
check with require_class_staff() that the trainer runs this class.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_roster_is_closed_to_other_trainers(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "long password 1")
    other = new_user("other@example.com", "long password 2")
    set_role(db_path, "trainer@example.com", "trainer")
    set_role(db_path, "other@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
    )
    if added.status_code != 201:
        raise RuntimeError(f"class not added: {added.status_code}")
    class_id = added.json()["id"]

    guest = new_user()
    saved = client.patch("/api/me", headers=guest, json={"health_notes": "Asthma-secret"})
    bought = client.post("/api/memberships", headers=guest, json={"plan": "basic"})
    booked = client.post("/api/bookings", headers=guest, json={"class_id": class_id})
    if (saved.status_code, bought.status_code, booked.status_code) != (200, 201, 201):
        raise RuntimeError("the member could not book")
    url = f"/api/classes/{class_id}/roster"
    if "Asthma-secret" not in client.get(url, headers=trainer).text:
        raise RuntimeError("the class's own trainer cannot see the roster")

    answer = client.get(url, headers=other)
    assert answer.status_code in (403, 404), "another trainer can open the roster"
