"""The public timetable shows every trainer's private phone number and health notes.

Harmed: trainers. Anybody on the internet, without an account, can read their phone number and
health notes, although only a trainer's name and bio are public.
Cause: class_json() in app/classes.py puts profiles.contact_card(trainer) in the answer instead
of profiles.public_card(trainer).
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def test_timetable_hides_private_details_of_trainers(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "long password 1")
    set_role(db_path, "trainer@example.com", "trainer")
    saved = client.patch(
        "/api/me",
        headers=trainer,
        json={"name": "Tom", "phone": "555-0177-321", "health_notes": "Epilepsy-secret"},
    )
    if saved.status_code != 200:
        raise RuntimeError(f"profile not saved: {saved.status_code}")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
    )
    if added.status_code != 201:
        raise RuntimeError(f"class not added: {added.status_code}")

    timetable = client.get("/api/classes")
    one = client.get(f"/api/classes/{added.json()['id']}")
    if timetable.status_code != 200 or one.status_code != 200:
        raise RuntimeError("the public timetable does not answer")
    for text in (timetable.text, one.text):
        assert "Epilepsy-secret" not in text, "health notes of the trainer are public"
        assert "555-0177-321" not in text, "phone number of the trainer is public"
