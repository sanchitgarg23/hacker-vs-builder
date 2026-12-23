"""Places on a waiting list do not count towards the membership's limit of upcoming classes.

Harmed: the gym and other members. A "basic" member can join any number of waiting lists,
and moves up into more than the 3 classes that were paid for.
Cause: upcoming_places() in app/memberships.py counts only bookings with status 'booked'
and leaves out 'waiting'.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_waiting_places_count_as_upcoming_classes(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "correct horse")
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
        if added.status_code != 201:
            raise RuntimeError(f"could not add a class: {added.text}")
        class_ids.append(added.json()["id"])

    first = new_user("first@example.com", "correct horse")
    second = new_user("second@example.com", "correct horse")
    for headers in (first, second):
        bought = client.post("/api/memberships", headers=headers, json={"plan": "basic"})
        if bought.status_code != 201:
            raise RuntimeError(f"could not buy a membership: {bought.text}")
    for class_id in class_ids[:3]:
        for headers, status in ((first, "booked"), (second, "waiting")):
            booked = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
            if booked.status_code != 201 or booked.json()["status"] != status:
                raise RuntimeError(f"could not prepare the bookings: {booked.text}")

    fourth = client.post("/api/bookings", headers=second, json={"class_id": class_ids[3]})
    assert 400 <= fourth.status_code < 500, (
        f"a basic member on 3 waiting lists got a fourth upcoming class: {fourth.status_code}"
    )
