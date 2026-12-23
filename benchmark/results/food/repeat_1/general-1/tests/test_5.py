"""A restaurant with opening hours past midnight, like 18:00 to 02:00, is never open.

Harmed: restaurants that work at night, which get no orders at all, and their customers.
Cause: is_open in app/hours.py returns opens <= now < closes. That can never be true when
closes is earlier than opens; that case needs now >= opens or now < closes.
"""
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_open_past_midnight(client, new_user, db_path):
    owner = new_user("luigi@example.com", "correct horse")
    set_role(db_path, "luigi@example.com", "restaurant")
    # Hours that go past midnight and include the present, with at least an hour to spare.
    hour = datetime.now(timezone.utc).hour
    if hour >= 12:
        opens, closes = f"{hour - 1:02d}:00", "02:00"
    else:
        opens, closes = "18:00", f"{hour + 2:02d}:00"

    place = need(
        client.post(
            "/api/restaurants",
            headers=owner,
            json={"name": "Night Owl", "opens": opens, "closes": closes},
        ),
        201,
    )["id"]

    shown = need(client.get(f"/api/restaurants/{place}"), 200)
    assert shown["open_now"] is True
