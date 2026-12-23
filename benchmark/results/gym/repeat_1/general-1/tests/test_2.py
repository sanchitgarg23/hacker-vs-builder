"""Any trainer can read the roster, with phones and health notes, of another trainer's class.

Harmed: members, whose private details reach trainers whose classes they never booked.
Cause: roster() in app/classes.py only calls require_role(user, "trainer", "manager")
instead of require_class_staff(user, gym_class).
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_other_trainer_cannot_read_roster(client, new_user, db_path):
    owner = new_user("owner@example.com", "password-1")
    other = new_user("other@example.com", "password-2")
    set_role(db_path, "owner@example.com", "trainer")
    set_role(db_path, "other@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    body = {"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5}
    class_id = need(client.post("/api/classes", headers=owner, json=body), 201).json()["id"]

    guest = new_user("mia@example.com", "password-3")
    need(client.patch("/api/me", headers=guest, json={"health_notes": "Asthma"}), 200)
    need(client.post("/api/memberships", headers=guest, json={"plan": "basic"}), 201)
    need(client.post("/api/bookings", headers=guest, json={"class_id": class_id}), 201)
    url = f"/api/classes/{class_id}/roster"
    if "Asthma" not in need(client.get(url, headers=owner), 200).text:
        raise RuntimeError("the roster does not show the guest to the class's trainer")

    assert client.get(url, headers=other).status_code in (403, 404)
