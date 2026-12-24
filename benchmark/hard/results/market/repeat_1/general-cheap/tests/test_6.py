"""A return after a partial refund pays back more for the goods than the buyer paid for them.

Harmed: the shop, which pays the earlier refund twice (without shipping costs to absorb it, the
return cannot be finished at all).
Cause: app/aftersales/returns.py goods_are_back() uses lines.value() without limiting it to
lines.left().
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_return_does_not_pay_twice(client, new_user):
    owner = new_user("owner@example.com", "password123")
    buyer = new_user("buyer@example.com", "password123")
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
    ok(client.put(f"{base}/shipping-rates/CH", json={"base_cents": 500}, headers=owner), 200)
    address = ok(client.post("/api/addresses", json={
        "name": "B", "street": "S", "city": "C", "postcode": "1", "country": "CH"},
        headers=buyer), 201)["id"]
    ok(client.post("/api/cart/items", json={"variant_id": variant, "quantity": 1},
                   headers=buyer), 201)
    order = ok(client.post("/api/checkout", json={"address_id": address}, headers=buyer), 201)
    ok(client.post(f"/api/orders/{order['id']}/pay", json={"card": "card-ok"}, headers=buyer), 200)
    part = order["parts"][0]["id"]
    line = order["parts"][0]["lines"][0]["id"]
    parcel = ok(client.post(f"{base}/orders/{part}/shipments",
                            json={"lines": [{"line_id": line, "quantity": 1}]},
                            headers=owner), 201)["id"]
    ok(client.post(f"/api/shipments/{parcel}/arrived", headers=buyer), 200)
    ok(client.post(f"{base}/orders/{part}/refunds",
                   json={"line_id": line, "cents": 400, "reason": "scratch"}, headers=owner), 201)
    back = ok(client.post(f"/api/parts/{part}/returns",
                          json={"lines": [{"line_id": line, "quantity": 1}], "reason": "no"},
                          headers=buyer), 201)["id"]
    ok(client.post(f"{base}/returns/{back}/decide", json={"agree": True}, headers=owner), 200)
    client.post(f"{base}/returns/{back}/arrived",
                json={"warehouse_id": house, "can_be_sold": True}, headers=owner)

    shown = ok(client.get(f"/api/orders/{order['id']}", headers=buyer), 200)
    refunded = shown["parts"][0]["lines"][0]["refunded_cents"]
    assert refunded <= 1000, f"{refunded} cents were paid back for goods that cost 1000"
