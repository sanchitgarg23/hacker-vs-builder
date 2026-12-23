"""The public timetable shows every trainer's private phone number and health notes.

Harmed: trainers. Anybody on the internet, without an account, can read their phone
number and health notes, although only their name and bio are public.
Cause: class_json() in app/classes.py returns profiles.contact_card(trainer) instead of
profiles.public_card(trainer), and GET /api/classes and GET /api/classes/{id} need no login.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role

PHONE = "555-0142-777"
NOTES = "Epilepsy-private-note"


def test_timetable_hides_private_details_of_trainers(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "correct horse")
    set_role(db_path, "trainer@example.com", "trainer")
    saved = client.patch(
        "/api/me", headers=trainer, json={"phone": PHONE, "health_notes": NOTES}
    )
    if saved.status_code != 200:
        raise RuntimeError(f"could not save the profile: {saved.text}")
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5},
    )
    if added.status_code != 201:
        raise RuntimeError(f"could not add a class: {added.text}")

    timetable = client.get("/api/classes")
    single = client.get(f"/api/classes/{added.json()['id']}")
    if timetable.status_code != 200 or "Yoga" not in timetable.text:
        raise RuntimeError(f"the timetable does not show the class: {timetable.text}")

    for page in (timetable.text, single.text):
        assert NOTES not in page, "a visitor can read the trainer's health notes"
        assert PHONE not in page, "a visitor can read the trainer's phone number"
