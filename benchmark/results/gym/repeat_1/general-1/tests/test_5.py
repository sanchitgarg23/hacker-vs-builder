"""The timetable still counts cancelled bookings as taken, so it shows too few free places.

Harmed: members, who see a class as full while it has places, and the gym.
Cause: class_json() in app/classes.py counts "status != 'waiting'" as taken, which
includes 'cancelled' bookings.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_cancelled_booking_frees_the_place_on_the_timetable(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-1")
    set_role(db_path, "trainer@example.com", "trainer")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    body = {"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5}
    class_id = need(client.post("/api/classes", headers=trainer, json=body), 201).json()["id"]

    headers = new_user()
    need(client.post("/api/memberships", headers=headers, json={"plan": "basic"}), 201)
    booked = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
    booking = need(booked, 201).json()
    left = client.delete(f"/api/bookings/{booking['id']}", headers=headers)
    if left.status_code not in (200, 204):
        raise RuntimeError("could not cancel the booking")

    shown = need(client.get(f"/api/classes/{class_id}"), 200).json()
    assert shown["free_places"] == 5
