"""Places on waiting lists do not count towards the membership's limit of upcoming classes.

Harmed: the gym and other members, because a basic member can hold far more than 3 upcoming
classes (and be moved up into all of them).
Cause: upcoming_places() in app/memberships.py counts only status 'booked', not 'waiting'.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_waiting_places_count_as_upcoming_classes(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-123")
    set_role(db_path, "trainer@example.com", "trainer")
    class_ids = []
    for hours in (48, 72, 96, 120):
        start = datetime.fromtimestamp(int(time.time()) + hours * 3600, timezone.utc).isoformat()
        body = {"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1}
        class_ids.append(need(client.post("/api/classes", headers=trainer, json=body), 201)["id"])

    filler, member = new_user(), new_user()
    need(client.post("/api/memberships", headers=filler, json={"plan": "plus"}), 201)
    need(client.post("/api/memberships", headers=member, json={"plan": "basic"}), 201)
    for class_id in class_ids[:3]:
        need(client.post("/api/bookings", headers=filler, json={"class_id": class_id}), 201)
        waiting = need(client.post("/api/bookings", headers=member, json={"class_id": class_id}), 201)
        if waiting["status"] != "waiting":
            raise RuntimeError("the member should be on the waiting list")

    fourth = client.post("/api/bookings", headers=member, json={"class_id": class_ids[3]})
    assert 400 <= fourth.status_code < 500, "a basic member got a fourth upcoming class"
