"""The timetable still counts a cancelled booking as a taken place.

Members are harmed: classes look fuller than they are, or full when places are free.
Cause: `class_json` in app/classes.py counts every booking with `status != 'waiting'`,
including 'cancelled' ones.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def test_cancelled_booking_frees_the_place(client, new_user, db_path):
    trainer = new_user("trainer@example.com")
    set_role(db_path, "trainer@example.com", "trainer")
    start = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
    )
    if added.status_code != 201:
        raise RuntimeError(added.text)
    class_id = added.json()["id"]
    headers = new_user()
    bought = client.post("/api/memberships", headers=headers, json={"plan": "basic"})
    booked = client.post("/api/bookings", headers=headers, json={"class_id": class_id})
    if bought.status_code != 201 or booked.status_code != 201:
        raise RuntimeError("preparation failed")
    cancelled = client.delete(f"/api/bookings/{booked.json()['id']}", headers=headers)
    if cancelled.status_code != 200:
        raise RuntimeError(cancelled.text)

    shown = client.get(f"/api/classes/{class_id}")
    if shown.status_code != 200:
        raise RuntimeError(shown.text)

    assert shown.json()["free_places"] == 5
