"""When somebody leaves the waiting list, a waiting person gets a place that does not exist.

Harmed: the gym and everybody in the class, because the class has more people than places.
Members can do it on purpose with a second account that joins and leaves the waiting list.
Cause: cancel() in app/bookings.py calls waitlist.promote_next() for every cancellation,
also when the cancelled booking was only "waiting" and no place became free.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_leaving_the_waiting_list_does_not_overfill_the_class(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "correct horse")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1},
    )
    if added.status_code != 201:
        raise RuntimeError(f"could not add a class: {added.text}")
    class_id = added.json()["id"]

    people, bookings = [], []
    for number in range(3):
        headers = new_user(f"member{number}@example.com", "correct horse")
        bought = client.post("/api/memberships", headers=headers, json={"plan": "basic"})
        booked = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
        if (bought.status_code, booked.status_code) != (201, 201):
            raise RuntimeError(f"could not book: {bought.text} {booked.text}")
        people.append(headers)
        bookings.append(booked.json())
    if [b["status"] for b in bookings] != ["booked", "waiting", "waiting"]:
        raise RuntimeError(f"unexpected start: {bookings}")

    left = client.delete(f"/api/bookings/{bookings[2]['id']}", headers=people[2])
    if left.status_code not in (200, 204):
        raise RuntimeError(f"could not leave the waiting list: {left.text}")

    states = [client.get("/api/bookings", headers=h).json()[0]["status"] for h in people[:2]]
    assert states == ["booked", "waiting"], f"the class has 1 place, but the bookings are {states}"
