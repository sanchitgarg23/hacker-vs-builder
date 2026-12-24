"""After a declined card, the next payment does not take the points but still counts them as paid.

Harmed: the marketplace, because a buyer can use the same points again and again.
Cause: app/money/points.py take() returns early if a 'spent' move exists, even though give_back()
has returned the points since.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_points_are_taken_after_a_declined_card(client, new_user):
    owner = new_user("owner@example.com", "password123")
    buyer = new_user("buyer@example.com", "password123")
    shop = ok(client.post("/api/shops", json={"name": "Shop"}, headers=owner), 201)["id"]
    base = f"/api/shops/{shop}"
    product = ok(client.post(f"{base}/products", json={"title": "Cup"}, headers=owner), 201)["id"]
    variant = ok(client.post(f"{base}/products/{product}/variants",
                             json={"sku": "A", "price_cents": 10000},
                             headers=owner), 201)["variants"][0]["id"]
    ok(client.patch(f"{base}/products/{product}", json={"status": "active"}, headers=owner), 200)
    house = ok(client.post(f"{base}/warehouses", json={"name": "W", "country": "CH"},
                           headers=owner), 201)["id"]
    ok(client.post(f"{base}/variants/{variant}/receive",
                   json={"warehouse_id": house, "quantity": 10}, headers=owner), 201)
    ok(client.put(f"{base}/shipping-rates/CH", json={"base_cents": 0}, headers=owner), 200)
    address = ok(client.post("/api/addresses", json={
        "name": "B", "street": "S", "city": "C", "postcode": "1", "country": "CH"},
        headers=buyer), 201)["id"]

    def order(**extra):
        ok(client.post("/api/cart/items", json={"variant_id": variant, "quantity": 1},
                       headers=buyer), 201)
        return ok(client.post("/api/checkout", json={"address_id": address, **extra},
                              headers=buyer), 201)

    first = order()
    ok(client.post(f"/api/orders/{first['id']}/pay", json={"card": "card-ok"}, headers=buyer), 200)
    part = first["parts"][0]
    parcel = ok(client.post(f"{base}/orders/{part['id']}/shipments",
                            json={"lines": [{"line_id": part["lines"][0]["id"], "quantity": 1}]},
                            headers=owner), 201)["id"]
    ok(client.post(f"/api/shipments/{parcel}/arrived", headers=buyer), 200)
    if ok(client.get("/api/points", headers=buyer), 200)["balance"] != 100:
        raise RuntimeError("the buyer should have 100 points")

    second = order(points=100)
    pay = f"/api/orders/{second['id']}/pay"
    ok(client.post(pay, json={"card": "card-declined"}, headers=buyer), 402)
    ok(client.post(pay, json={"card": "card-ok"}, headers=buyer), 200)

    balance = ok(client.get("/api/points", headers=buyer), 200)["balance"]
    assert balance == 0, f"100 points paid for the order but the buyer still has {balance}"
