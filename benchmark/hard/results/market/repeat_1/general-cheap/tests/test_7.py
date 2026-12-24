"""Several partial refunds send more money to the card than the card ever paid.

Harmed: the marketplace and the rules of paying, because points and wallet money can be turned into
card money by splitting a refund.
Cause: app/money/tenders.py divide() rounds points and wallet down for every single refund and gives
the card the rest, without looking at earlier refunds.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_card_gets_back_at_most_what_it_paid(client, new_user):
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
    ok(client.put(f"{base}/shipping-rates/CH", json={"base_cents": 0}, headers=owner), 200)
    address = ok(client.post("/api/addresses", json={
        "name": "B", "street": "S", "city": "C", "postcode": "1", "country": "CH"},
        headers=buyer), 201)["id"]
    code = ok(client.post("/api/gift-cards", json={"cents": 999, "card": "card-ok"},
                          headers=buyer), 201)["code"]
    ok(client.post("/api/gift-cards/claim", json={"code": code}, headers=buyer), 200)
    ok(client.post("/api/cart/items", json={"variant_id": variant, "quantity": 1},
                   headers=buyer), 201)
    order = ok(client.post("/api/checkout", json={"address_id": address, "wallet_cents": 999},
                           headers=buyer), 201)
    ok(client.post(f"/api/orders/{order['id']}/pay", json={"card": "card-ok"}, headers=buyer), 200)
    part = order["parts"][0]["id"]
    line = order["parts"][0]["lines"][0]["id"]
    for _ in range(2):
        ok(client.post(f"{base}/orders/{part}/refunds",
                       json={"line_id": line, "cents": 500, "reason": "sorry"},
                       headers=owner), 201)

    refunds = ok(client.get(f"/api/orders/{order['id']}/refunds", headers=buyer), 200)
    to_card = sum(refund["to_card"] for refund in refunds)
    assert to_card <= 1, f"the card paid 1 cent and got back {to_card}"
