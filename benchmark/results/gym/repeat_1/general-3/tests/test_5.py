"""The timetable still counts cancelled bookings as taken, so it shows too few free places.

Harmed: members, who see a class as full although it has places, and the gym that loses guests.
Cause: class_json() in app/classes.py counts every booking with status != 'waiting' as taken,
which includes 'cancelled'.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_a_cancelled_place_is_shown_as_free(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-123")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    class_id = need(
        client.post(
            "/api/classes",
            headers=trainer,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
        ),
        201,
    )["id"]
    url = f"/api/classes/{class_id}"

    member = new_user()
    need(client.post("/api/memberships", headers=member, json={"plan": "basic"}), 201)
    booking = need(client.post("/api/bookings", headers=member, json={"class_id": class_id}), 201)
    if need(client.get(url), 200)["free_places"] != 4:
        raise RuntimeError("one booking should leave 4 free places")
    cancelled = client.delete(f"/api/bookings/{booking['id']}", headers=member)
    if cancelled.status_code not in (200, 204):
        raise RuntimeError(f"could not cancel: {cancelled.text}")

    free = need(client.get(url), 200)["free_places"]
    assert free == 5, f"nobody has a place, but only {free} of 5 places are shown as free"
