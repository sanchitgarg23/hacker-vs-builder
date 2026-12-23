"""The timetable still counts cancelled bookings as taken, so it shows too few free places.

Harmed: members who see "0 places free" for a class that has room, and the gym that loses them.
Cause: class_json() in app/classes.py counts every booking with status != 'waiting' as taken,
which includes 'cancelled' bookings.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_a_cancelled_place_is_free_again(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password123")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    gym_class = need(
        client.post(
            "/api/classes",
            headers=trainer,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 2},
        ),
        201,
    )
    member = new_user()
    need(client.post("/api/memberships", headers=member, json={"plan": "basic"}), 201)
    booking = need(
        client.post("/api/bookings", headers=member, json={"class_id": gym_class["id"]}), 201
    )
    cancelled = client.delete(f"/api/bookings/{booking['id']}", headers=member)
    if cancelled.status_code not in (200, 204):
        raise RuntimeError(f"could not cancel: {cancelled.status_code}")

    shown = need(client.get("/api/classes"), 200)
    if len(shown) != 1:
        raise RuntimeError("preparation failed: the class is not on the timetable")
    assert shown[0]["free_places"] == 2, "nobody has a place, so both places are free"
