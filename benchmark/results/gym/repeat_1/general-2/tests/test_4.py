"""Places on waiting lists do not count for the membership's limit of upcoming classes.

Harmed: the gym and honest members. A "basic" member can join any number of waiting lists and,
when places become free, hold far more than the 3 classes the plan allows.
Cause: upcoming_places() in app/memberships.py counts only bookings with status 'booked', not
'waiting'.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_waiting_places_count_for_the_limit(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "long password 1")
    set_role(db_path, "trainer@example.com", "trainer")
    now = int(time.time())
    class_ids = []
    for hours in (48, 72, 96, 120):
        start = datetime.fromtimestamp(now + hours * 3600, timezone.utc).isoformat()
        added = client.post(
            "/api/classes",
            headers=trainer,
            json={
                "title": "Yoga",
                "room": "studio",
                "starts_at": start,
                "minutes": 60,
                "capacity": 1,
            },
        )
        if added.status_code != 201:
            raise RuntimeError(f"class not added: {added.status_code}")
        class_ids.append(added.json()["id"])

    first, waiter = new_user(), new_user()
    for headers, plan in ((first, "plus"), (waiter, "basic")):
        bought = client.post("/api/memberships", headers=headers, json={"plan": plan})
        if bought.status_code != 201:
            raise RuntimeError("membership not bought")
    for class_id in class_ids[:3]:
        for headers, expected in ((first, "booked"), (waiter, "waiting")):
            made = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
            if made.status_code != 201 or made.json()["status"] != expected:
                raise RuntimeError(f"expected a booking with status {expected}")

    fourth = client.post("/api/bookings", headers=waiter, json={"class_id": class_ids[3]})
    assert 400 <= fourth.status_code < 500, "a basic member got a fourth upcoming class"
