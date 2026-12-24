"""Cancelling the rest of a partly sent order also frees pieces promised to other buyers.

Harmed: other buyers and the shop, because the same pieces can be sold twice.
Cause: app/stock/reservations.py release() subtracts the whole `quantity` from `reserved`, although
use() already subtracted the `used` pieces.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_other_reservations_stay(client, new_user):
    owner = new_user("owner@example.com", "password123")
    first = new_user("a@example.com", "password123")
    second = new_user("b@example.com", "password123")
    shop = ok(client.post("/api/shops", json={"name": "Shop"}, headers=owner), 201)["id"]
    base = f"/api/shops/{shop}"
    product = ok(client.post(f"{base}/products", json={"title": "Cup"}, headers=owner), 201)["id"]
    variant = ok(client.post(f"{base}/products/{product}/variants",
                             json={"sku": "A", "price_cents": 1000},
                             headers=owner), 201)["variants"][0]["id"]
    ok(client.patch(f"{base}/products/{product}", json={"status": "active"}, headers=owner), 200)
    house = ok(client.post(f"{base}/warehouses", json={"name": "W", "country": "CH"},
                           headers=owner), 201)["id"]
    ok(client.post(f"{base}/variants/{variant}/receive",
                   json={"warehouse_id": house, "quantity": 10}, headers=owner), 201)
    ok(client.put(f"{base}/shipping-rates/CH", json={"base_cents": 0}, headers=owner), 200)

    def order(buyer, quantity):
        address = ok(client.post("/api/addresses", json={
            "name": "B", "street": "S", "city": "C", "postcode": "1", "country": "CH"},
            headers=buyer), 201)["id"]
        ok(client.post("/api/cart/items", json={"variant_id": variant, "quantity": quantity},
                       headers=buyer), 201)
        return ok(client.post("/api/checkout", json={"address_id": address}, headers=buyer), 201)

    mine = order(first, 3)
    ok(client.post(f"/api/orders/{mine['id']}/pay", json={"card": "card-ok"}, headers=first), 200)
    part = mine["parts"][0]
    ok(client.post(f"{base}/orders/{part['id']}/shipments",
                   json={"lines": [{"line_id": part["lines"][0]["id"], "quantity": 2}]},
                   headers=owner), 201)
    order(second, 5)
    ok(client.post(f"/api/parts/{part['id']}/cancel", headers=first), 200)

    level = ok(client.get(f"{base}/variants/{variant}/stock", headers=owner), 200)[0]
    assert level["reserved"] == 5, f"5 pieces are promised, the site says {level['reserved']}"
