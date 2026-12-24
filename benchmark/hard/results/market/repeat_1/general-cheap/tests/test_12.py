"""The 30 days for returns start with the first parcel, so goods in a later parcel cannot be returned.

Harmed: buyers whose order was sent in several parcels.
Cause: app/delivery/shipments.py arrived() keeps only the first arrival in shop_orders.delivered_at,
and app/aftersales/returns.py ask_for_return() counts the 30 days from it.
"""
import sqlite3


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_goods_that_just_arrived_can_go_back(client, new_user, db_path):
    owner = new_user("owner@example.com", "password123")
    buyer = new_user("buyer@example.com", "password123")
    shop = ok(client.post("/api/shops", json={"name": "Shop"}, headers=owner), 201)["id"]
    base = f"/api/shops/{shop}"
    house = ok(client.post(f"{base}/warehouses", json={"name": "W", "country": "CH"},
                           headers=owner), 201)["id"]
    ok(client.put(f"{base}/shipping-rates/CH", json={"base_cents": 0}, headers=owner), 200)
    for sku in ("A", "B"):
        product = ok(client.post(f"{base}/products", json={"title": sku}, headers=owner), 201)["id"]
        variant = ok(client.post(f"{base}/products/{product}/variants",
                                 json={"sku": sku, "price_cents": 1000},
                                 headers=owner), 201)["variants"][0]["id"]
        ok(client.patch(f"{base}/products/{product}", json={"status": "active"},
                        headers=owner), 200)
        ok(client.post(f"{base}/variants/{variant}/receive",
                       json={"warehouse_id": house, "quantity": 5}, headers=owner), 201)
        ok(client.post("/api/cart/items", json={"variant_id": variant, "quantity": 1},
                       headers=buyer), 201)
    address = ok(client.post("/api/addresses", json={
        "name": "B", "street": "S", "city": "C", "postcode": "1", "country": "CH"},
        headers=buyer), 201)["id"]
    order = ok(client.post("/api/checkout", json={"address_id": address}, headers=buyer), 201)
    ok(client.post(f"/api/orders/{order['id']}/pay", json={"card": "card-ok"}, headers=buyer), 200)
    part = order["parts"][0]["id"]
    early, late = [line["id"] for line in order["parts"][0]["lines"]]

    def send_and_receive(line):
        parcel = ok(client.post(f"{base}/orders/{part}/shipments",
                                json={"lines": [{"line_id": line, "quantity": 1}]},
                                headers=owner), 201)["id"]
        ok(client.post(f"/api/shipments/{parcel}/arrived", headers=buyer), 200)

    send_and_receive(early)
    with sqlite3.connect(db_path) as con:  # The first parcel arrived 31 days ago.
        for table, column in (("shipments", "sent_at"), ("shipments", "delivered_at"),
                              ("shop_orders", "delivered_at")):
            con.execute(f"UPDATE {table} SET {column} = {column} - 31 * 86400")
    con.close()
    send_and_receive(late)

    asked = client.post(f"/api/parts/{part}/returns",
                        json={"lines": [{"line_id": late, "quantity": 1}], "reason": "no"},
                        headers=buyer)

    assert asked.status_code == 201, f"goods that arrived today cannot go back: {asked.text}"
