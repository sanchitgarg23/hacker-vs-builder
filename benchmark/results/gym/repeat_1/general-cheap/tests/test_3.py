"""Leaving the waiting list of a full class gives the next waiting person a place that does not exist.

The gym and the members are harmed: the class gets more people than places.
Cause: `cancel` in app/bookings.py calls `waitlist.promote_next` even when the
cancelled booking was only 'waiting', so no place became free.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def test_leaving_waiting_list_does_not_overfill(client, new_user, db_path):
    trainer = new_user("trainer@example.com")
    set_role(db_path, "trainer@example.com", "trainer")
    start = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 1},
    )
    if added.status_code != 201:
        raise RuntimeError(added.text)
    members, bookings = [], []
    for _ in range(3):
        headers = new_user()
        bought = client.post("/api/memberships", headers=headers, json={"plan": "basic"})
        booked = client.post("/api/bookings", headers=headers, json={"class_id": added.json()["id"]})
        if bought.status_code != 201 or booked.status_code != 201:
            raise RuntimeError("preparation failed")
        members.append(headers)
        bookings.append(booked.json())

    left = client.delete(f"/api/bookings/{bookings[1]['id']}", headers=members[1])
    if left.status_code != 200:
        raise RuntimeError(left.text)

    third = client.get("/api/bookings", headers=members[2]).json()[0]
    assert third["status"] == "waiting"
