"""The timetable still counts cancelled bookings as taken places.

Harmed: members, who see a class as full although it has free places, and the gym,
whose classes stay empty.
Cause: class_json() in app/classes.py counts every booking with status != 'waiting' as
taken, and that includes 'cancelled'.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_cancelled_place_is_shown_as_free(client, new_user, db_path):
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
    url = f"/api/classes/{added.json()['id']}"

    member = new_user("member@example.com", "correct horse")
    bought = client.post("/api/memberships", headers=member, json={"plan": "basic"})
    booked = client.post("/api/bookings", headers=member, json={"class_id": added.json()["id"]})
    if (bought.status_code, booked.status_code) != (201, 201):
        raise RuntimeError(f"could not book: {bought.text} {booked.text}")
    if client.get(url).json()["free_places"] != 0:
        raise RuntimeError("the booked class should be full")
    cancelled = client.delete(f"/api/bookings/{booked.json()['id']}", headers=member)
    if cancelled.status_code not in (200, 204):
        raise RuntimeError(f"could not cancel: {cancelled.text}")

    free = client.get(url).json()["free_places"]
    assert free == 1, f"the only booking was cancelled, but {free} of 1 places are shown as free"
