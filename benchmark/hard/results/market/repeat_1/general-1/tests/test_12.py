"""Goods from a later parcel cannot be sent back if the first parcel arrived more than 30 days ago.

Harmed: buyers of an order in several parcels. They can lose the right to return goods before they get them.
Cause: arrived() in app/delivery/shipments.py keeps the date of the first parcel in
shop_orders.delivered_at (COALESCE), and ask_for_return() in app/aftersales/returns.py counts the 30 days
from there for all goods.
"""
import sqlite3

HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_goods_that_arrived_today_can_be_sent_back(client, new_user, db_path):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner, bea = new_user(), new_user()
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    house = call("POST", shop + "/warehouses", owner, name="Main", country="CH")["id"]
    call("PUT", shop + "/shipping-rates/CH", owner, base_cents=0)
    address = call("POST", "/addresses", bea, **HOME)["id"]
    for title in ("Lamp", "Cup"):
        product = f"{shop}/products/{call('POST', shop + '/products', owner, title=title)['id']}"
        made = call("POST", product + "/variants", owner, sku=title, price_cents=1000)
        variant = made["variants"][0]["id"]
        call("PATCH", product, owner, status="active")
        call("POST", f"{shop}/variants/{variant}/receive", owner, warehouse_id=house, quantity=5)
        call("POST", "/cart/items", bea, variant_id=variant, quantity=1)
    order = call("POST", "/checkout", bea, address_id=address)
    part = call("POST", f"/orders/{order['id']}/pay", bea, card="card-ok")["parts"][0]
    first, second = (line["id"] for line in part["lines"])

    def deliver(line_id):
        parcel = call("POST", f"{shop}/orders/{part['id']}/shipments", owner,
                      lines=[{"line_id": line_id, "quantity": 1}])
        call("POST", f"/shipments/{parcel['id']}/arrived", bea)

    deliver(first)
    # Make the first parcel 31 days older.
    con = sqlite3.connect(str(db_path))
    try:
        days = 31 * 86400
        con.execute("UPDATE orders SET created_at = created_at - ?, expires_at = expires_at - ?, "
                    "paid_at = paid_at - ?", (days, days, days))
        con.execute("UPDATE shipments SET sent_at = sent_at - ?, delivered_at = delivered_at - ?",
                    (days, days))
        con.execute("UPDATE shop_orders SET delivered_at = delivered_at - ?", (days,))
        con.commit()
    finally:
        con.close()
    deliver(second)

    answer = client.post(f"/api/parts/{part['id']}/returns", headers=bea,
                         json={"reason": "Too big", "lines": [{"line_id": second, "quantity": 1}]})
    assert answer.status_code == 201, (
        f"The goods arrived today, but cannot be sent back: {answer.status_code} {answer.text[:200]}")
