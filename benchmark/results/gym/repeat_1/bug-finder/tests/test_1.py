"""Leaving the waiting list of a full class gives the next person a place that does not exist.

Harmed: everybody in the class, because it gets more people than places. The person who moved
up can also be charged a late fee for that place.
Cause: cancel() in app/bookings.py calls waitlist.promote_next() for every cancellation, also
when the cancelled booking was only 'waiting' and no place became free.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_leaving_the_waiting_list_does_not_overfill_the_class(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password123")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    gym_class = need(
        client.post(
            "/api/classes",
            headers=trainer,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1},
        ),
        201,
    )

    people, bookings = [], []
    for _ in range(3):
        headers = new_user()
        need(client.post("/api/memberships", headers=headers, json={"plan": "basic"}), 201)
        bookings.append(
            need(client.post("/api/bookings", headers=headers, json={"class_id": gym_class["id"]}), 201)
        )
        people.append(headers)
    if [b["status"] for b in bookings] != ["booked", "waiting", "waiting"]:
        raise RuntimeError("preparation failed: expected one booked and two waiting")

    left = client.delete(f"/api/bookings/{bookings[1]['id']}", headers=people[1])
    if left.status_code not in (200, 204):
        raise RuntimeError(f"could not leave the waiting list: {left.status_code}")

    first = need(client.get("/api/bookings", headers=people[0]), 200)[0]["status"]
    third = need(client.get("/api/bookings", headers=people[2]), 200)[0]["status"]
    assert (first, third) == ("booked", "waiting"), "a class with 1 place has 2 booked people"
