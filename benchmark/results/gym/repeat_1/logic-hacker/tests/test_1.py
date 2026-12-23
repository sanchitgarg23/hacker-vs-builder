"""Leaving the waiting list gives the next waiting person a place in a class that is still full.

Harmed: everybody in the class and the trainer, because the class gets more people
than places. A member can let a friend in this way: both join the waiting list and
one of them leaves it, which is free.
Cause: `cancel` in app/bookings.py calls `waitlist.promote_next` after every
cancellation, also when the cancelled booking was only "waiting" and freed no place.
`promote_next` in app/waitlist.py does not check the capacity either.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_leaving_the_waiting_list_does_not_overfill_the_class(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-1")
    set_role(db_path, "trainer@example.com", "trainer")
    starts_at = (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
    body = {"title": "Yoga", "room": "studio", "starts_at": starts_at, "minutes": 60, "capacity": 1}
    class_id = need(client.post("/api/classes", headers=trainer, json=body), 201)["id"]

    people, bookings = [], []
    for _ in range(3):
        headers = new_user()
        need(client.post("/api/memberships", headers=headers, json={"plan": "basic"}), 201)
        booking = need(client.post("/api/bookings", headers=headers, json={"class_id": class_id}), 201)
        people.append(headers)
        bookings.append(booking)
    if [b["status"] for b in bookings] != ["booked", "waiting", "waiting"]:
        raise RuntimeError("Preparation failed: expected one booked and two waiting people")

    left = client.delete(f"/api/bookings/{bookings[1]['id']}", headers=people[1])
    if left.status_code not in (200, 204):
        raise RuntimeError(f"Preparation failed: {left.status_code} {left.text}")

    statuses = [
        booking["status"]
        for headers in people
        for booking in need(client.get("/api/bookings", headers=headers), 200)
    ]
    assert statuses.count("booked") == 1, "A class with 1 place has more than 1 person in it"
