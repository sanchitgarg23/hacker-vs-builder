"""A restaurant with opening hours past midnight refuses every order, also while it is open.

Harmed: restaurants open like 18:00 to 02:00, which can never sell, and their customers.
Cause: is_open in app/hours.py returns opens <= now < closes, which is never true when
closes is earlier in the day than opens. place_order relies on it.
"""
from datetime import datetime, timezone

from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_order_during_hours_that_go_past_midnight(client, new_user, db_path):
    # Hours of 23 hours that go past midnight and include the present time.
    # They still include it if the clock reaches the next hour during the test.
    opens = datetime.now(timezone.utc).hour or 23
    owner = new_user("luigi@example.com", "password123")
    set_role(db_path, "luigi@example.com", "restaurant")
    customer = new_user("ana@example.com", "password123")
    place = need(client.post("/api/restaurants", headers=owner, json={
        "name": "Luigi", "opens": f"{opens:02d}:00", "closes": f"{opens - 1:02d}:00",
    }), 201)["id"]
    pizza = need(client.post(f"/api/restaurants/{place}/menu", headers=owner, json={
        "name": "Pizza", "price_cents": 1200,
    }), 201)["id"]

    order = client.post("/api/orders", headers=customer, json={
        "restaurant_id": place, "address": "5 Oak Road",
        "items": [{"item_id": pizza, "quantity": 1}],
    })
    assert order.status_code == 201, f"open restaurant refused the order: {order.text}"
