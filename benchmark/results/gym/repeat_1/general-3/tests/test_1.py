"""The public timetable shows every trainer's private phone number and health notes.

Harmed: trainers, whose phone and health notes can be read by anybody without logging in.
Cause: class_json() in app/classes.py uses profiles.contact_card(trainer) instead of
profiles.public_card(trainer).
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_timetable_hides_private_trainer_details(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-123")
    set_role(db_path, "trainer@example.com", "trainer")
    need(
        client.patch(
            "/api/me",
            headers=trainer,
            json={"phone": "555-867-5309", "health_notes": "Secret epilepsy"},
        ),
        200,
    )
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    class_id = need(
        client.post(
            "/api/classes",
            headers=trainer,
            json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
        ),
        201,
    )["id"]

    listing = client.get("/api/classes")
    single = client.get(f"/api/classes/{class_id}")
    if not need(listing, 200):
        raise RuntimeError("the class is not in the timetable")
    need(single, 200)

    for response in (listing, single):
        assert "555-867-5309" not in response.text, "a visitor can read the trainer's phone number"
        assert "Secret epilepsy" not in response.text, "a visitor can read the trainer's health notes"
