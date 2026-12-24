"""Changing the dishes of an order keeps the old coupon discount instead of working it out again.

Harmed: a customer with a percentage coupon who adds dishes pays too much, and a restaurant
gives too much away when dishes are taken out, even below the coupon's minimum order.
Cause: `change_order` in app/orders.py uses `min(order["discount_cents"], subtotal)`. It
never calls `coupons.discount(coupon, subtotal)`, which new orders use. The idea says that a
changed order follows the same rules as a new one.
"""
from app.staff import set_role


def prepared(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_changed_order_gets_the_discount_of_its_new_dishes(client, new_user, db_path):
    owner = new_user("coupon-owner@example.com", "password-123")
    set_role(db_path, "coupon-owner@example.com", "restaurant")
    customer = new_user("coupon-customer@example.com", "password-123")

    place = prepared(
        client.post(
            "/api/restaurants",
            headers=owner,
            json={
                "name": "Luigi",
                "opens": "00:00",
                "closes": "00:00",
                "delivery_fee_cents": 250,
            },
        ),
        201,
    )["id"]
    dish = prepared(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Pizza", "price_cents": 1000},
        ),
        201,
    )["id"]
    prepared(
        client.post(
            f"/api/restaurants/{place}/coupons",
            headers=owner,
            json={"code": "TEN", "kind": "percent", "value": 10},
        ),
        201,
    )
    order = prepared(
        client.post(
            "/api/orders",
            headers=customer,
            json={
                "restaurant_id": place,
                "address": "5 Oak Road",
                "coupon": "TEN",
                "items": [{"item_id": dish, "quantity": 1}],
            },
        ),
        201,
    )
    if order["discount_cents"] != 100:
        raise RuntimeError(f"The new order has an unexpected discount: {order}")

    changed = prepared(
        client.put(
            f"/api/orders/{order['id']}/items",
            headers=customer,
            json={"items": [{"item_id": dish, "quantity": 5}]},
        ),
        200,
    )
    # 10% of 5000 is 500; the delivery fee of 250 comes on top.
    assert (changed["discount_cents"], changed["total_cents"]) == (500, 4750), changed
