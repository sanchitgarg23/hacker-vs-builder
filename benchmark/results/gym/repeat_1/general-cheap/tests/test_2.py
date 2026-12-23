"""Any trainer can read the roster of another trainer's class, with phone numbers and health notes.

Members are harmed: trainers whose classes they never booked see their private details.
Cause: `roster` in app/classes.py only calls `require_role(user, "trainer", "manager")`
and never `require_class_staff`.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def test_other_trainer_cannot_read_roster(client, new_user, db_path):
    owner = new_user("owner@example.com")
    set_role(db_path, "owner@example.com", "trainer")
    other = new_user("other@example.com")
    set_role(db_path, "other@example.com", "trainer")
    start = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    added = client.post(
        "/api/classes",
        headers=owner,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
    )
    if added.status_code != 201:
        raise RuntimeError(added.text)
    class_id = added.json()["id"]
    member = new_user("member@example.com")
    saved = client.patch(
        "/api/me",
        headers=member,
        json={"phone": "555-0142-9911", "health_notes": "private-asthma-note"},
    )
    bought = client.post("/api/memberships", headers=member, json={"plan": "basic"})
    booked = client.post("/api/bookings", headers=member, json={"class_id": class_id})
    if (saved.status_code, bought.status_code, booked.status_code) != (200, 201, 201):
        raise RuntimeError("preparation failed")

    seen = client.get(f"/api/classes/{class_id}/roster", headers=other)

    assert "555-0142-9911" not in seen.text
    assert "private-asthma-note" not in seen.text
