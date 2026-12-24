"""A supporter who has joined the shop's team can still decide the dispute against that shop or for it.

Harmed: buyers, because the decision is no longer neutral.
Cause: app/aftersales/cases.py decide() does not call require_neutral(), unlike notes and messages.
"""
from app.staff import set_role


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_team_member_cannot_decide(client, new_user, db_path):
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
    part = order["parts"][0]["id"]
    case = ok(client.post(f"/api/parts/{part}/dispute", json={"text": "late"},
                          headers=buyer), 201)["id"]
    ok(client.post(f"/api/support/cases/{case}/take", headers=support), 200)
    invited = client.post(f"{base}/invitations",
                          json={"email": "support@example.com", "role": "packer"}, headers=owner)
    if invited.status_code == 201:
        client.post(f"/api/invitations/{invited.json()['id']}/accept", headers=support)
    team = ok(client.get(f"{base}/team", headers=owner), 200)
    if not any(member["email"] == "support@example.com" for member in team):
        return  # A site that keeps the supporter out of the team is also correct.

    decided = client.post(f"/api/support/cases/{case}/decide",
                          json={"outcome": "nothing", "message": "no"}, headers=support)

    assert decided.status_code in (403, 404, 409), "a team member of the shop decided the case"
