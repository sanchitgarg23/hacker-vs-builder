"""Any trainer can read the phone numbers and health notes in another trainer's roster.

Harmed: members. Their private phone number and health notes go to trainers whose classes
they never booked. Only the trainer of a class they booked and the managers may see them.
Cause: roster() in app/classes.py only calls require_role(user, "trainer", "manager"),
not require_class_staff(user, gym_class), so it never checks whose class it is.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role

PHONE = "555-0162-7741"
NOTES = "Private-asthma-note"


def test_other_trainers_cannot_read_member_details(client, new_user, db_path):
    trainer = new_user("trainer@example.com", "correct horse")
    set_role(db_path, "trainer@example.com", "trainer")
    other = new_user("other@example.com", "correct horse")
    set_role(db_path, "other@example.com", "trainer")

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
    class_id = added.json()["id"]

    member = new_user("mia@example.com", "correct horse")
    saved = client.patch(
        "/api/me", headers=member, json={"phone": PHONE, "health_notes": NOTES}
    )
    bought = client.post("/api/memberships", headers=member, json={"plan": "basic"})
    booked = client.post("/api/bookings", headers=member, json={"class_id": class_id})
    if (saved.status_code, bought.status_code, booked.status_code) != (200, 201, 201):
        raise RuntimeError("Could not prepare the member's booking")

    url = f"/api/classes/{class_id}/roster"
    own = client.get(url, headers=trainer)
    if own.status_code != 200 or NOTES not in own.text:
        raise RuntimeError("The class's own trainer cannot see the roster")

    response = client.get(url, headers=other)
    assert PHONE not in response.text, "Another trainer can read the member's phone number"
    assert NOTES not in response.text, "Another trainer can read the member's health notes"
