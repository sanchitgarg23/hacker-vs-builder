"""Any courier can mark an order as delivered that another courier is carrying.

Harmed: the courier who carries the order, who loses the address before arriving, and the
customer, who sees "delivered" without having any food.
Cause: delivered in app/deliveries.py only checks the role courier. It never compares
order["courier_id"] with the user.
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_only_the_courier_of_the_order_can_deliver_it(client, new_user, db_path):
    owner = new_user("luigi@example.com", "correct horse")
    carl = new_user("carl@example.com", "correct horse")
    cleo = new_user("cleo@example.com", "correct horse")
    customer = new_user("ana@example.com", "correct horse")
    set_role(db_path, "luigi@example.com", "restaurant")
    set_role(db_path, "carl@example.com", "courier")
    set_role(db_path, "cleo@example.com", "courier")
    place = need(
        client.post(
            "/api/restaurants",
            headers=owner,
            json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
        ),
        201,
    )["id"]
    dish = need(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Pizza", "price_cents": 1200},
        ),
        201,
    )["id"]
    order_id = need(
        client.post(
            "/api/orders",
            headers=customer,
            json={
                "restaurant_id": place,
                "address": "5 Oak Road",
                "items": [{"item_id": dish, "quantity": 1}],
            },
        ),
        201,
    )["id"]
    need(client.post(f"/api/orders/{order_id}/accept", headers=owner), 200)
    need(client.post(f"/api/orders/{order_id}/ready", headers=owner), 200)
    need(client.post(f"/api/deliveries/{order_id}/pick-up", headers=carl), 200)

    answer = client.post(f"/api/deliveries/{order_id}/delivered", headers=cleo)

    order = need(client.get(f"/api/orders/{order_id}", headers=customer), 200)
    assert answer.status_code in (403, 404, 409)
    assert order["status"] == "on_the_way"
