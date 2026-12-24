"""Sending goods back after a partial refund pays the buyer more than the goods cost.

Harmed: the shop, which pays 18.00 for a lamp that was sold for 10.00.
Cause: goods_are_back() in app/aftersales/returns.py pays lines.value() without looking at what was
already paid back for the line. cancel_rest() in app/buying/cancellations.py does limit it to lines.left().
"""
HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_a_line_is_never_paid_back_above_its_price(client, new_user):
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
    parcel = call("POST", f"{shop}/orders/{part['id']}/shipments", owner,
                  lines=[{"line_id": line["id"], "quantity": 1} for line in part["lines"]])
    call("POST", f"/shipments/{parcel['id']}/arrived", bea)

    lamp = part["lines"][0]["id"]
    call("POST", f"{shop}/orders/{part['id']}/refunds", owner, line_id=lamp, cents=800, reason="Scratch")
    back = call("POST", f"/parts/{part['id']}/returns", bea, reason="Too big",
                lines=[{"line_id": lamp, "quantity": 1}])
    call("POST", f"{shop}/returns/{back['id']}/decide", owner, agree=True)
    call("POST", f"{shop}/returns/{back['id']}/arrived", owner, warehouse_id=house, can_be_sold=True)

    refunded = call("GET", f"/orders/{order['id']}", bea)["refunded_cents"]
    assert refunded <= 1000, f"{refunded} cents were paid back for a lamp that cost 1000"
