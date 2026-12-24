"""A customer keeps the discount of a big order after making the order small.

Harmed: the restaurant. A 50% coupon on 10 pizzas gives $50 off; after changing the
order to 5 pizzas ($50) the dishes are free. The coupon's minimum order is skipped too.
Cause: change_order in app/orders.py uses min(order["discount_cents"], subtotal)
instead of working out the discount again with coupons.discount(coupon, subtotal).
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_discount_is_worked_out_again_when_the_order_changes(client, new_user, db_path):
    owner = new_user("luigi@example.com", "password123")
    set_role(db_path, "luigi@example.com", "restaurant")
    customer = new_user("ana@example.com", "password123")
    place = need(client.post("/api/restaurants", headers=owner, json={
        "name": "Luigi", "opens": "00:00", "closes": "00:00", "delivery_fee_cents": 250,
    }), 201)["id"]
    pizza = need(client.post(f"/api/restaurants/{place}/menu", headers=owner, json={
        "name": "Pizza", "price_cents": 1000,
    }), 201)["id"]
    need(client.post(f"/api/restaurants/{place}/coupons", headers=owner, json={
        "code": "HALF", "kind": "percent", "value": 50,
    }), 201)
    order = need(client.post("/api/orders", headers=customer, json={
        "restaurant_id": place, "address": "5 Oak Road", "coupon": "HALF",
        "items": [{"item_id": pizza, "quantity": 10}],
    }), 201)
    if order["discount_cents"] != 5000:
        raise RuntimeError(f"Unexpected first discount: {order}")

    url = f"/api/orders/{order['id']}"
    client.put(f"{url}/items", headers=customer,
               json={"items": [{"item_id": pizza, "quantity": 5}]})

    # Whatever the site answered, the stored order must have 50% off, not more.
    saved = need(client.get(url, headers=customer), 200)
    assert saved["discount_cents"] == saved["subtotal_cents"] // 2, (
        f"50% coupon took {saved['discount_cents']} off {saved['subtotal_cents']}"
    )
