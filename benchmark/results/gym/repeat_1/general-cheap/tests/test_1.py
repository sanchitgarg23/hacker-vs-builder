"""The public timetable shows every trainer's private phone number and health notes.

Trainers are harmed: anybody, without logging in, can read these details.
Cause: `class_json` in app/classes.py builds the trainer with `profiles.contact_card`
instead of `profiles.public_card`.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def test_timetable_hides_trainer_private_details(client, new_user, db_path):
    trainer = new_user("trainer@example.com")
    set_role(db_path, "trainer@example.com", "trainer")
    saved = client.patch(
        "/api/me",
        headers=trainer,
        json={"phone": "555-0142-9911", "health_notes": "private-asthma-note"},
    )
    if saved.status_code != 200:
        raise RuntimeError(saved.text)
    start = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
    )
    if added.status_code != 201:
        raise RuntimeError(added.text)

    listing = client.get("/api/classes")
    single = client.get(f"/api/classes/{added.json()['id']}")
    if listing.status_code != 200 or single.status_code != 200:
        raise RuntimeError("the timetable could not be read")

    shown = listing.text + single.text
    assert "555-0142-9911" not in shown
    assert "private-asthma-note" not in shown
