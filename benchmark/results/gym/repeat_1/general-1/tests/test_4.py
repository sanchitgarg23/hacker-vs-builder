"""Places on waiting lists do not count towards the membership's limit of upcoming classes.

Harmed: the gym and other members. A basic member can join any number of waiting lists
and, when places become free, hold more than the 3 classes the plan allows.
Cause: upcoming_places() in app/memberships.py counts only status 'booked', not 'waiting'.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_waiting_places_count_as_upcoming_classes(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-1")
    set_role(db_path, "trainer@example.com", "trainer")
    filler, headers = new_user(), new_user()
    need(client.post("/api/memberships", headers=filler, json={"plan": "plus"}), 201)
    need(client.post("/api/memberships", headers=headers, json={"plan": "basic"}), 201)

    classes = []
    for day in (2, 3, 4, 5):
        start = datetime.fromtimestamp(int(time.time()) + day * 86400, timezone.utc).isoformat()
        body = {"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1}
        class_id = need(client.post("/api/classes", headers=trainer, json=body), 201).json()["id"]
        need(client.post("/api/bookings", headers=filler, json={"class_id": class_id}), 201)
        classes.append(class_id)

    for class_id in classes[:3]:
        joined = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
        if need(joined, 201).json()["status"] != "waiting":
            raise RuntimeError("the member should be on the waiting list")

    fourth = client.post("/api/bookings", headers=headers, json={"class_id": classes[3]})
    assert fourth.status_code in (400, 402, 403, 409, 422)
