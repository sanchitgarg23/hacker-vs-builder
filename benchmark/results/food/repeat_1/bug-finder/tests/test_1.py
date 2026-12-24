"""A restaurant whose opening hours go past midnight is always shown as closed and gets no orders.

Harmed: every restaurant with hours like 18:00 to 02:00, and its customers. Such a
restaurant can never receive an order, at any time of the day.
Cause: `is_open` in app/hours.py only checks `opens <= now < closes`. When `opens` is later
than `closes`, no time can satisfy both comparisons.
"""
from datetime import datetime, timedelta, timezone

from app.staff import set_role


def prepared(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_restaurant_open_past_midnight_takes_orders(client, new_user, db_path):
    owner = new_user("night-owner@example.com", "password-123")
    set_role(db_path, "night-owner@example.com", "restaurant")
    customer = new_user("night-customer@example.com", "password-123")

    # Hours of 23 hours a day that pass midnight and include the present moment by at
    # least an hour. `opens` and `closes` are on the same date, with `opens` the later one.
    now = datetime.now(timezone.utc)
    if now.hour >= 12:
        opens, closes = now - timedelta(hours=1), now - timedelta(hours=2)
    else:
        opens, closes = now + timedelta(hours=2), now + timedelta(hours=1)
    opens, closes = opens.strftime("%H:%M"), closes.strftime("%H:%M")
    if not opens > closes:
        raise RuntimeError("The chosen hours do not go past midnight")

    place = prepared(
        client.post(
            "/api/restaurants",
            headers=owner,
            json={"name": "Night Kitchen", "opens": opens, "closes": closes},
        ),
        201,
    )["id"]
    dish = prepared(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Soup", "price_cents": 1000},
        ),
        201,
    )["id"]

    shown = prepared(client.get(f"/api/restaurants/{place}"), 200)
    assert shown["open_now"] is True, f"Open {opens} to {closes}, but shown as closed at {now}"
    order = client.post(
        "/api/orders",
        headers=customer,
        json={
            "restaurant_id": place,
            "address": "5 Oak Road",
            "items": [{"item_id": dish, "quantity": 1}],
        },
    )
    assert order.status_code == 201, order.text
