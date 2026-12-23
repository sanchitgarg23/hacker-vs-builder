"""The public timetable gives every visitor the trainer's private phone number and health notes.

Harmed: every trainer with a class. No login is needed to read their data.
Cause: class_json() in app/classes.py uses profiles.contact_card(trainer), which adds
phone and health_notes, where only profiles.public_card(trainer) (name and bio) is public.
"""
import time
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_timetable_hides_private_trainer_details(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "password-1")
    set_role(db_path, "trainer@example.com", "trainer")
    details = {"phone": "555 0177", "health_notes": "Secret heart condition"}
    need(client.patch("/api/me", headers=trainer, json=details), 200)
    start = datetime.fromtimestamp(int(time.time()) + 48 * 3600, timezone.utc).isoformat()
    body = {"title": "Yoga", "room": "studio", "starts_at": start, "minutes": 60, "capacity": 5}
    class_id = need(client.post("/api/classes", headers=trainer, json=body), 201).json()["id"]

    timetable = need(client.get("/api/classes"), 200).text
    one = need(client.get(f"/api/classes/{class_id}"), 200).text
    if "Yoga" not in timetable or "Yoga" not in one:
        raise RuntimeError("the class is not shown")
    for shown in (timetable, one):
        assert "Secret heart condition" not in shown
        assert "555 0177" not in shown
