"""Any courier can mark an order as delivered that another courier is carrying.

Harmed: the customer, whose order counts as delivered while it is still on the way,
and the courier who carries it, who can no longer see the address.
Cause: delivered() in app/deliveries.py only checks the courier role. It never
compares order["courier_id"] with the user.
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_only_the_courier_who_picked_up_can_deliver(client, new_user, db_path):
    owner = new_user("luigi@example.com", "correct horse")
    set_role(db_path, "luigi@example.com", "restaurant")
    carl = new_user("carl@example.com", "correct horse")
    set_role(db_path, "carl@example.com", "courier")
    cleo = new_user("cleo@example.com", "correct horse")
    set_role(db_path, "cleo@example.com", "courier")
    customer = new_user("ana@example.com", "correct horse")
    place = need(
        client.post(
            "/api/restaurants",
            headers=owner,
            json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
        ),
        201,
    ).json()["id"]
    dish = need(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Pizza", "price_cents": 1200},
        ),
        201,
    ).json()["id"]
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
    ).json()["id"]
    need(client.post(f"/api/orders/{order_id}/accept", headers=owner), 200)
    need(client.post(f"/api/orders/{order_id}/ready", headers=owner), 200)
    need(client.post(f"/api/deliveries/{order_id}/pick-up", headers=carl), 200)

    attack = client.post(f"/api/deliveries/{order_id}/delivered", headers=cleo)

    order = need(client.get(f"/api/orders/{order_id}", headers=customer), 200).json()
    assert attack.status_code in (403, 404, 409) and order["status"] == "on_the_way", (
        f"The other courier got {attack.status_code}, the order is now {order['status']}"
    )
