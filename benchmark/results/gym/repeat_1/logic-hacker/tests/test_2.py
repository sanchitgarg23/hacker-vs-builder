"""Places on a waiting list do not count towards the limit of upcoming classes.

Harmed: the gym and the other members. A member with the $39 plan can hold any number
of waiting places, and when these move up, has more than the 3 classes the plan allows.
Cause: `upcoming_places` in app/memberships.py counts only bookings with the status
'booked', but a place on a waiting list must count as an upcoming class too.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_waiting_places_count_as_upcoming_classes(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-1")
    set_role(db_path, "trainer@example.com", "trainer")
    now = datetime.now(timezone.utc)

    def add_class(hours, capacity):
        body = {
            "title": "Yoga",
            "room": "studio",
            "starts_at": (now + timedelta(hours=hours)).isoformat(),
            "minutes": 60,
            "capacity": capacity,
        }
        return need(client.post("/api/classes", headers=trainer, json=body), 201)["id"]

    def book(headers, class_id):
        return client.post("/api/bookings", headers=headers, json={"class_id": class_id})

    other, member = new_user(), new_user()
    need(client.post("/api/memberships", headers=other, json={"plan": "plus"}), 201)
    need(client.post("/api/memberships", headers=member, json={"plan": "basic"}), 201)

    for hours in (48, 72, 96):
        class_id = add_class(hours, capacity=1)
        need(book(other, class_id), 201)
        if need(book(member, class_id), 201)["status"] != "waiting":
            raise RuntimeError("Preparation failed: the member should be on the waiting list")

    fourth = book(member, add_class(120, capacity=5))
    assert 400 <= fourth.status_code < 500, (
        "A basic member with 3 places on waiting lists could book a 4th upcoming class"
    )
