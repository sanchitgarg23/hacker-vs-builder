"""A cancelled booking still lowers the number of free places in the timetable.

Harmed: members and the gym. An empty class is shown as full, so people stay away. One
member can make any class look full by booking and cancelling it again and again for free.
Cause: `class_json` in app/classes.py counts every booking whose status is not 'waiting'
as a taken place, so bookings with the status 'cancelled' are counted too.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_a_cancelled_place_is_free_again(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-1")
    set_role(db_path, "trainer@example.com", "trainer")
    starts_at = (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
    body = {"title": "Yoga", "room": "studio", "starts_at": starts_at, "minutes": 60, "capacity": 2}
    class_id = need(client.post("/api/classes", headers=trainer, json=body), 201)["id"]
    url = f"/api/classes/{class_id}"
    if need(client.get(url), 200)["free_places"] != 2:
        raise RuntimeError("Preparation failed: a new class should have 2 free places")

    member = new_user()
    need(client.post("/api/memberships", headers=member, json={"plan": "basic"}), 201)
    booking = need(client.post("/api/bookings", headers=member, json={"class_id": class_id}), 201)
    cancelled = client.delete(f"/api/bookings/{booking['id']}", headers=member)
    if cancelled.status_code not in (200, 204):
        raise RuntimeError(f"Preparation failed: {cancelled.status_code} {cancelled.text}")

    assert need(client.get(url), 200)["free_places"] == 2, (
        "Nobody has a place in the class, but not all places are shown as free"
    )
