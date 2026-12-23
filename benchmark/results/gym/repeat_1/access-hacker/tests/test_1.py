"""The public timetable shows every trainer's private phone number and health notes.

Harmed: all trainers. Anybody on the internet, without an account, can read these details.
Cause: class_json() in app/classes.py builds "trainer" with profiles.contact_card(), which
includes phone and health_notes, instead of profiles.public_card(). GET /api/classes and
GET /api/classes/{class_id} need no login and return it.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role

PHONE = "555 0142 777"
NOTES = "Private-epilepsy-note"


def test_timetable_hides_private_details_of_trainers(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "trainer password")
    set_role(db_path, "trainer@example.com", "trainer")
    saved = client.patch(
        "/api/me", headers=trainer, json={"phone": PHONE, "health_notes": NOTES}
    )
    if saved.status_code != 200:
        raise RuntimeError(f"could not save the profile: {saved.text}")
    starts_at = (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
    added = client.post(
        "/api/classes",
        headers=trainer,
        json={
            "title": "Yoga",
            "room": "studio",
            "starts_at": starts_at,
            "minutes": 60,
            "capacity": 5,
        },
    )
    if added.status_code != 201:
        raise RuntimeError(f"could not add the class: {added.text}")

    timetable = client.get("/api/classes")
    one = client.get(f"/api/classes/{added.json()['id']}")
    if timetable.status_code != 200 or one.status_code != 200 or not timetable.json():
        raise RuntimeError("the public timetable does not show the class")

    for shown in (timetable.text, one.text):
        assert PHONE not in shown, "a visitor can read the trainer's phone number"
        assert NOTES not in shown, "a visitor can read the trainer's health notes"
