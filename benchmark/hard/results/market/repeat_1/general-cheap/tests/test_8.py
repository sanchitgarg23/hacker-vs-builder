"""The note a supporter writes when handing a case over is shown to the buyer and the shop.

Harmed: support staff, buyers and shops, because internal remarks leak into the order history.
Cause: app/aftersales/cases.py hand_over() calls timeline.add() without internal=True.
"""
from app.staff import set_role


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_hand_over_note_is_internal(client, new_user, db_path):
    owner = new_user("owner@example.com", "password123")
    buyer = new_user("buyer@example.com", "password123")
    first = new_user("one@example.com", "password123")
    second = new_user("two@example.com", "password123")
    set_role(db_path, "one@example.com", "support")
    set_role(db_path, "two@example.com", "support")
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
    part = order["parts"][0]["id"]
    case = ok(client.post(f"/api/parts/{part}/dispute", json={"text": "late"},
                          headers=buyer), 201)["id"]
    ok(client.post(f"/api/support/cases/{case}/take", headers=first), 200)
    second_id = ok(client.get("/api/me", headers=second), 200)["id"]
    ok(client.post(f"/api/support/cases/{case}/hand-over",
                   json={"user_id": second_id, "note": "SECRET-NOTE"}, headers=first), 200)

    for_buyer = client.get(f"/api/orders/{order['id']}/timeline", headers=buyer).text
    for_shop = client.get(f"{base}/orders/{part}", headers=owner).text

    assert "SECRET-NOTE" not in for_buyer, "the buyer reads the note for the colleague"
    assert "SECRET-NOTE" not in for_shop, "the shop reads the note for the colleague"
