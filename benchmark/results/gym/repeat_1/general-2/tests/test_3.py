"""When somebody leaves the waiting list of a full class, another person gets a place that does not exist.

Harmed: everybody in the class, which then has more people than places.
Cause: cancel() in app/bookings.py calls waitlist.promote_next() after every cancellation, also
when the cancelled booking was only "waiting" and so no place became free.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_leaving_the_waiting_list_does_not_overfill_the_class(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "long password 1")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1},
    )
    if added.status_code != 201:
        raise RuntimeError(f"class not added: {added.status_code}")

    people, bookings = [], []
    for _ in range(3):
        headers = new_user()
        bought = client.post("/api/memberships", headers=headers, json={"plan": "basic"})
        booked = client.post(
            "/api/bookings", headers=headers, json={"class_id": added.json()["id"]}
        )
        if (bought.status_code, booked.status_code) != (201, 201):
            raise RuntimeError("a member could not book")
        people.append(headers)
        bookings.append(booked.json())
    if [b["status"] for b in bookings] != ["booked", "waiting", "waiting"]:
        raise RuntimeError("unexpected start of the waiting list")

    left = client.delete(f"/api/bookings/{bookings[1]['id']}", headers=people[1])
    if left.status_code not in (200, 204):
        raise RuntimeError(f"could not leave the waiting list: {left.status_code}")

    states = [client.get("/api/bookings", headers=h).json()[0]["status"] for h in people]
    assert states.count("booked") == 1, f"a class with 1 place has these bookings: {states}"
