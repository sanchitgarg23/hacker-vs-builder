"""The timetable keeps counting cancelled bookings as taken places.

Harmed: visitors and members, who see a class as full although it has free places, and the gym,
which loses bookings.
Cause: class_json() in app/classes.py counts every booking with status != 'waiting' as taken, so
'cancelled' bookings are included.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_cancelled_place_is_shown_as_free_again(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "long password 1")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 2},
    )
    if added.status_code != 201:
        raise RuntimeError(f"class not added: {added.status_code}")
    class_id = added.json()["id"]

    guest = new_user()
    bought = client.post("/api/memberships", headers=guest, json={"plan": "basic"})
    booked = client.post("/api/bookings", headers=guest, json={"class_id": class_id})
    if (bought.status_code, booked.status_code) != (201, 201):
        raise RuntimeError("the member could not book")
    cancelled = client.delete(f"/api/bookings/{booked.json()['id']}", headers=guest)
    if cancelled.status_code not in (200, 204):
        raise RuntimeError(f"could not cancel: {cancelled.status_code}")

    shown = client.get(f"/api/classes/{class_id}")
    if shown.status_code != 200:
        raise RuntimeError("the class is not shown")
    assert shown.json()["free_places"] == 2, "the cancelled place still counts as taken"
