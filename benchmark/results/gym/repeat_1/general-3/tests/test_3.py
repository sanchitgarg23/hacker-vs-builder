"""When somebody leaves the waiting list of a full class, another waiting person gets a place.

Harmed: the trainer and the guests, because the class then has more people than places.
Cause: cancel() in app/bookings.py always calls waitlist.promote_next(), even when the
cancelled booking was only waiting and no place became free.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_leaving_the_waiting_list_does_not_overfill_the_class(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-123")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    class_id = need(
        client.post(
            "/api/classes",
            headers=trainer,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1},
        ),
        201,
    )["id"]

    people, bookings = [], []
    for _ in range(3):
        headers = new_user()
        need(client.post("/api/memberships", headers=headers, json={"plan": "basic"}), 201)
        people.append(headers)
        bookings.append(
            need(client.post("/api/bookings", headers=headers, json={"class_id": class_id}), 201)
        )
    if [b["status"] for b in bookings] != ["booked", "waiting", "waiting"]:
        raise RuntimeError("the class did not fill up as expected")

    left = client.delete(f"/api/bookings/{bookings[1]['id']}", headers=people[1])
    if left.status_code not in (200, 204):
        raise RuntimeError(f"could not leave the waiting list: {left.text}")

    roster = need(client.get(f"/api/classes/{class_id}/roster", headers=trainer), 200)
    booked = [row for row in roster if row["status"] == "booked"]
    assert len(booked) == 1, f"{len(booked)} people have a place in a class with 1 place"
