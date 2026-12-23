"""A changed order keeps the old coupon discount, so a customer can get dishes for free.

Harmed: restaurants. A customer places a large order with a percentage coupon and then makes
it small: the discount of the large order stays and pays for all the dishes. The minimum
order of the coupon is not checked again either. An honest customer who adds dishes gets
too little discount.
Cause: change_order in app/orders.py uses min(order["discount_cents"], subtotal) instead of
calculating it again with coupons.discount(coupon, subtotal).
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_discount_follows_the_changed_dishes(client, new_user, db_path):
    owner = new_user("luigi@example.com", "correct horse")
    set_role(db_path, "luigi@example.com", "restaurant")
    customer = new_user("ana@example.com", "correct horse")
    place = need(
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
    dish = need(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Pizza", "price_cents": 1000},
        ),
        201,
    )["id"]
    need(
        client.post(
            f"/api/restaurants/{place}/coupons",
            headers=owner,
            json={"code": "TEN", "kind": "percent", "value": 10},
        ),
        201,
    )
    order = need(
        client.post(
            "/api/orders",
            headers=customer,
            json={
                "restaurant_id": place,
                "address": "5 Oak Road",
                "items": [{"item_id": dish, "quantity": 10}],
                "coupon": "TEN",
            },
        ),
        201,
    )
    if order["discount_cents"] != 1000:
        raise RuntimeError(f"Unexpected first discount: {order}")

    changed = need(
        client.put(
            f"/api/orders/{order['id']}/items",
            headers=customer,
            json={"items": [{"item_id": dish, "quantity": 1}]},
        ),
        200,
    )

    # 10% of 1000 is 100, and the delivery fee of 250 comes on top.
    assert (changed["discount_cents"], changed["total_cents"]) == (100, 1150)
