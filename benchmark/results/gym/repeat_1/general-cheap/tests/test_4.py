"""Places on a waiting list do not count towards the membership's limit of upcoming classes.

The gym and other members are harmed: a basic member can hold more than 3 upcoming
classes and be moved into all of them.
Cause: `upcoming_places` in app/memberships.py counts only bookings with status 'booked'.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def test_waiting_places_count_towards_limit(client, new_user, db_path):
    trainer = new_user("trainer@example.com")
    set_role(db_path, "trainer@example.com", "trainer")
    classes = []
    for days in (2, 3, 4, 5):
        start = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
        added = client.post(
            "/api/classes",
            headers=trainer,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60,
                  "capacity": 1},
        )
        if added.status_code != 201:
            raise RuntimeError(added.text)
        classes.append(added.json()["id"])

    def member():
        headers = new_user()
        bought = client.post("/api/memberships", headers=headers, json={"plan": "basic"})
        if bought.status_code != 201:
            raise RuntimeError(bought.text)
        return headers

    for class_id in classes[:3]:
        filled = client.post("/api/bookings", headers=member(), json={"class_id": class_id})
        if filled.status_code != 201:
            raise RuntimeError(filled.text)
    headers = member()
    for class_id in classes[:3]:
        waiting = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
        if waiting.status_code != 201 or waiting.json()["status"] != "waiting":
            raise RuntimeError(waiting.text)

    fourth = client.post("/api/bookings", headers=headers, json={"class_id": classes[3]})

    assert fourth.status_code in (400, 403, 409, 422)
