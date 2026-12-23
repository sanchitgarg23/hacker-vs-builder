"""Any trainer can read the roster of another trainer's class, with phones and health notes.

Harmed: members, whose private details are shown to trainers whose classes they never booked.
Cause: roster() in app/classes.py calls require_role(user, "trainer", "manager") instead of
require_class_staff(user, gym_class).
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_other_trainers_cannot_read_the_roster(client, new_user, db_path):
    owner = new_user("owner@example.com", "password-123")
    set_role(db_path, "owner@example.com", "trainer")
    other = new_user("other@example.com", "password-123")
    set_role(db_path, "other@example.com", "trainer")

    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    class_id = need(
        client.post(
            "/api/classes",
            headers=owner,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
        ),
        201,
    )["id"]

    guest = new_user()
    need(client.patch("/api/me", headers=guest, json={"health_notes": "Secret asthma"}), 200)
    need(client.post("/api/memberships", headers=guest, json={"plan": "basic"}), 201)
    need(client.post("/api/bookings", headers=guest, json={"class_id": class_id}), 201)
    url = f"/api/classes/{class_id}/roster"
    if "Secret asthma" not in str(need(client.get(url, headers=owner), 200)):
        raise RuntimeError("the class's own trainer does not see the guest")

    response = client.get(url, headers=other)
    assert response.status_code in (403, 404), "another trainer can open the roster"
    assert "Secret asthma" not in response.text
