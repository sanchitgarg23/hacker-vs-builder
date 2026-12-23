"""A restaurant whose opening hours go past midnight is always closed.

Restaurants with hours like 18:00 to 02:00 can never take an order, and their
customers cannot order from them.
Cause: `is_open` in app/hours.py returns `opens <= now < closes`, which is never
true when `opens` is later than `closes`.
"""
from datetime import datetime, timezone

from app.staff import set_role


def test_open_past_midnight(client, new_user, db_path, monkeypatch):
    late = int(datetime(2030, 1, 1, 23, 0, tzinfo=timezone.utc).timestamp())
    monkeypatch.setattr("app.clock.now", lambda: late)
    owner = new_user("owner@example.com", "password123")
    set_role(db_path, "owner@example.com", "restaurant")
    place = client.post(
        "/api/restaurants", headers=owner,
        json={"name": "Luigi", "opens": "18:00", "closes": "02:00"},
    )
    if place.status_code != 201:
        raise RuntimeError("no restaurant")

    shown = client.get(f"/api/restaurants/{place.json()['id']}")
    if shown.status_code != 200:
        raise RuntimeError("restaurant not shown")
    assert shown.json()["open_now"] is True
