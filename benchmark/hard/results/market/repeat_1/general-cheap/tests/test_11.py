"""Product page and cart show pieces from switched-off warehouses as available, but nobody can buy them.

Harmed: buyers, who see stock and are then refused at checkout.
Cause: app/stock/levels.py available() counts all warehouses, while reservations.reserve() uses only
active ones.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_inactive_stock_is_not_available(client, new_user):
    owner = new_user("owner@example.com", "password123")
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
    ok(client.patch(f"{base}/warehouses/{house}", json={"active": False}, headers=owner), 200)

    shown = ok(client.get(f"/api/products/{product}"), 200)["variants"][0]["available"]

    assert shown == 0, f"{shown} pieces are shown as available but none can be ordered"
