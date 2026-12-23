"""Changing an order keeps the old discount amount instead of applying the coupon again.

A customer who makes the order smaller keeps a discount that is too large, even
below the coupon's minimum, so the restaurant loses money. A customer who makes
it bigger gets too little off and pays too much.
Cause: `change_order` in app/orders.py uses
`min(order["discount_cents"], subtotal)` and not `coupons.discount(coupon, subtotal)`.
"""
from app.staff import set_role


def test_changed_order_gets_the_right_discount(client, new_user, db_path):
    owner = new_user("owner@example.com", "password123")
    set_role(db_path, "owner@example.com", "restaurant")
    customer = new_user("customer@example.com", "password123")
    place = client.post(
        "/api/restaurants", headers=owner,
        json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
    )
    if place.status_code != 201:
        raise RuntimeError("no restaurant")
    place_id = place.json()["id"]
    dish = client.post(
        f"/api/restaurants/{place_id}/menu", headers=owner,
        json={"name": "Pizza", "price_cents": 1200},
    )
    if dish.status_code != 201:
        raise RuntimeError("no dish")
    dish_id = dish.json()["id"]
    coupon = client.post(
        f"/api/restaurants/{place_id}/coupons", headers=owner,
        json={"code": "TEN", "kind": "percent", "value": 10},
    )
    if coupon.status_code != 201:
        raise RuntimeError("no coupon")
    order = client.post(
        "/api/orders", headers=customer,
        json={
            "restaurant_id": place_id,
            "address": "5 Oak Road",
            "coupon": "TEN",
            "items": [{"item_id": dish_id, "quantity": 4}],
        },
    )
    if order.status_code != 201:
        raise RuntimeError("no order")

    changed = client.put(
        f"/api/orders/{order.json()['id']}/items", headers=customer,
        json={"items": [{"item_id": dish_id, "quantity": 1}]},
    )
    if changed.status_code != 200:
        raise RuntimeError("the change failed")
    assert changed.json()["discount_cents"] == 120
