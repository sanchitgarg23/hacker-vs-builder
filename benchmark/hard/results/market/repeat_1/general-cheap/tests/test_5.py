"""Once support takes a dispute, the disputed money is no longer on hold.

Harmed: the buyer and the marketplace, because the owner can pay out the money before the decision.
Cause: app/aftersales/disputes.py money_on_hold() counts only status 'open', not 'in_review'.
"""
from app.staff import set_role


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_money_stays_on_hold_during_review(client, new_user, db_path):
    owner = new_user("owner@example.com", "password123")
    buyer = new_user("buyer@example.com", "password123")
    support = new_user("support@example.com", "password123")
    set_role(db_path, "support@example.com", "support")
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
    ok(client.post("/api/cart/items", json={"variant_id": variant, "quantity": 1},
                   headers=buyer), 201)
    order = ok(client.post("/api/checkout", json={"address_id": address}, headers=buyer), 201)
    ok(client.post(f"/api/orders/{order['id']}/pay", json={"card": "card-ok"}, headers=buyer), 200)
    part = order["parts"][0]
    parcel = ok(client.post(f"{base}/orders/{part['id']}/shipments",
                            json={"lines": [{"line_id": part["lines"][0]["id"], "quantity": 1}]},
                            headers=owner), 201)["id"]
    ok(client.post(f"/api/shipments/{parcel}/arrived", headers=buyer), 200)
    case = ok(client.post(f"/api/parts/{part['id']}/dispute", json={"text": "broken"},
                          headers=buyer), 201)["id"]
    ok(client.post(f"/api/support/cases/{case}/take", headers=support), 200)

    money = ok(client.get(f"{base}/payouts", headers=owner), 200)

    assert money["available_cents"] == 0, "disputed money can be paid out during the review"
