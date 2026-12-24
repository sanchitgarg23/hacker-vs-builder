"""A courier can mark an order as delivered that another courier is carrying.

Harmed: the customer and the real courier, who loses the address before arriving.
Cause: delivered in app/deliveries.py checks the courier role and the status, but never
compares order["courier_id"] with the user.
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_only_the_courier_with_the_order_can_deliver_it(client, new_user, db_path):
    people = {}
    for name, role in (("luigi", "restaurant"), ("carl", "courier"), ("cleo", "courier")):
        people[name] = new_user(f"{name}@example.com", "password123")
        set_role(db_path, f"{name}@example.com", role)
    customer = new_user("ana@example.com", "password123")
    owner = people["luigi"]
    place = need(client.post("/api/restaurants", headers=owner, json={
        "name": "Luigi", "opens": "00:00", "closes": "00:00",
    }), 201)["id"]
    pizza = need(client.post(f"/api/restaurants/{place}/menu", headers=owner, json={
        "name": "Pizza", "price_cents": 1200,
    }), 201)["id"]
    order_id = need(client.post("/api/orders", headers=customer, json={
        "restaurant_id": place, "address": "5 Oak Road",
        "items": [{"item_id": pizza, "quantity": 1}],
    }), 201)["id"]
    need(client.post(f"/api/orders/{order_id}/accept", headers=owner), 200)
    need(client.post(f"/api/orders/{order_id}/ready", headers=owner), 200)
    need(client.post(f"/api/deliveries/{order_id}/pick-up", headers=people["carl"]), 200)

    client.post(f"/api/deliveries/{order_id}/delivered", headers=people["cleo"])

    order = need(client.get(f"/api/orders/{order_id}", headers=customer), 200)
    assert order["status"] == "on_the_way", (
        f"a courier without the order changed it to {order['status']}"
    )
