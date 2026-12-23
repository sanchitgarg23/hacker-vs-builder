"""The public timetable gives away every trainer's phone number and health notes.

Harmed: trainers. Anybody on the internet, without an account, can read their private
phone number and health notes. Only a trainer's name and bio are meant to be public.
Cause: class_json() in app/classes.py returns profiles.contact_card(trainer) instead of
profiles.public_card(trainer). GET /api/classes and GET /api/classes/{id} need no login.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role

PHONE = "555-0147-8823"
NOTES = "Private-epilepsy-note"


def test_public_timetable_hides_trainer_private_details(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "correct horse")
    set_role(db_path, "trainer@example.com", "trainer")
    saved = client.patch(
        "/api/me", headers=trainer, json={"phone": PHONE, "health_notes": NOTES}
    )
    if saved.status_code != 200:
        raise RuntimeError(f"Could not save the profile: {saved.status_code}")
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=48)
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={
            "title": "Yoga",
            "room": "studio",
            "starts_at": start.isoformat(),
            "minutes": 60,
            "capacity": 5,
        },
    )
    if added.status_code != 201:
        raise RuntimeError(f"Could not add the class: {added.status_code}")

    timetable = client.get("/api/classes")
    one = client.get(f"/api/classes/{added.json()['id']}")
    if timetable.status_code != 200 or "Yoga" not in timetable.text:
        raise RuntimeError("The public timetable does not show the class")

    for response in (timetable, one):
        assert PHONE not in response.text, "A visitor can read the trainer's phone number"
        assert NOTES not in response.text, "A visitor can read the trainer's health notes"
