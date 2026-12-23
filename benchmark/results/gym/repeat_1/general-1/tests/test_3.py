"""When somebody leaves the waiting list of a full class, the next person gets a place that does not exist.

Harmed: trainers and guests, because the class ends up with more people than places.
Cause: cancel() in app/bookings.py always calls waitlist.promote_next(), also when the
cancelled booking was only 'waiting' and no place became free.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_leaving_the_waiting_list_does_not_overfill_the_class(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-1")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    body = {"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1}
    class_id = need(client.post("/api/classes", headers=trainer, json=body), 201).json()["id"]

    people, bookings = [], []
    for _ in range(3):
        headers = new_user()
        need(client.post("/api/memberships", headers=headers, json={"plan": "basic"}), 201)
        booked = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
        people.append(headers)
        bookings.append(need(booked, 201).json())
    if [b["status"] for b in bookings] != ["booked", "waiting", "waiting"]:
        raise RuntimeError("the class did not fill up as expected")

    left = client.delete(f"/api/bookings/{bookings[1]['id']}", headers=people[1])
    if left.status_code not in (200, 204):
        raise RuntimeError("could not leave the waiting list")

    states = [
        need(client.get("/api/bookings", headers=headers), 200).json()[0]["status"]
        for headers in (people[0], people[2])
    ]
    assert states.count("booked") == 1, "a class with 1 place has 2 booked people"
