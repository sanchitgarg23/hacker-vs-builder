"""Any courier can mark another courier's order as delivered.

The customer, who may never get the food, and the courier carrying it are harmed.
The carrying courier also loses sight of the address.
Cause: `delivered` in app/deliveries.py never compares `order["courier_id"]`
with the user who sends the request.
"""
from app.staff import set_role


def test_only_the_carrying_courier_delivers(client, new_user, db_path):
    def person(email, role):
        headers = new_user(email, "password123")
        if role != "customer":
            set_role(db_path, email, role)
        return headers

    owner = person("owner@example.com", "restaurant")
    customer = person("customer@example.com", "customer")
    carrier = person("carl@example.com", "courier")
    other = person("cleo@example.com", "courier")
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
    order = client.post(
        "/api/orders", headers=customer,
        json={
            "restaurant_id": place_id,
            "address": "5 Oak Road",
            "items": [{"item_id": dish.json()["id"], "quantity": 1}],
        },
    )
    if order.status_code != 201:
        raise RuntimeError("no order")
    order_id = order.json()["id"]
    for url, headers in (
        (f"/api/orders/{order_id}/accept", owner),
        (f"/api/orders/{order_id}/ready", owner),
        (f"/api/deliveries/{order_id}/pick-up", carrier),
    ):
        if client.post(url, headers=headers).status_code != 200:
            raise RuntimeError(f"step failed: {url}")

    answer = client.post(f"/api/deliveries/{order_id}/delivered", headers=other)
    status = client.get(f"/api/orders/{order_id}", headers=customer).json()["status"]
    assert answer.status_code in (403, 404, 409)
    assert status == "on_the_way"
