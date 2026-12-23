"""Places on a waiting list do not count towards the membership's limit of upcoming classes.

Harmed: the gym and other members. A basic member can join any number of waiting lists and,
when places become free, end up with more than the 3 classes the plan allows.
Cause: upcoming_places() in app/memberships.py counts only bookings with status 'booked',
while the rules say that a place on a waiting list counts as an upcoming class.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_waiting_places_count_towards_the_limit(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password123")
    set_role(db_path, "trainer@example.com", "trainer")
    now = int(time.time())
    class_ids = []
    for days in (2, 3, 4, 5):
        start = datetime.fromtimestamp(now + days * 86400, timezone.utc).isoformat()
        added = client.post(
            "/api/classes",
            headers=trainer,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1},
        )
        class_ids.append(need(added, 201)["id"])

    other, member = new_user(), new_user()
    need(client.post("/api/memberships", headers=other, json={"plan": "plus"}), 201)
    need(client.post("/api/memberships", headers=member, json={"plan": "basic"}), 201)
    for class_id in class_ids[:3]:
        need(client.post("/api/bookings", headers=other, json={"class_id": class_id}), 201)
        mine = need(client.post("/api/bookings", headers=member, json={"class_id": class_id}), 201)
        if mine["status"] != "waiting":
            raise RuntimeError("preparation failed: the member should be on the waiting list")

    fourth = client.post("/api/bookings", headers=member, json={"class_id": class_ids[3]})
    assert 400 <= fourth.status_code < 500, "a basic member got a fourth upcoming class"
