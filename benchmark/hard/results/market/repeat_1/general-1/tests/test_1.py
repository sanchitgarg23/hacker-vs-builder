"""After a declined card, the second try to pay gives the buyer the points discount for free.

Harmed: the marketplace, which pays for points that the buyer still has. This can be repeated for ever.
Cause: points.take() in app/money/points.py stops when the order has any 'spent' entry, even if those
points were given back after the declined card. payments.settle() then counts them as paid.
"""
HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_points_are_spent_when_the_second_try_to_pay_works(client, new_user):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner, bea = new_user(), new_user()
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    house = call("POST", shop + "/warehouses", owner, name="Main", country="CH")["id"]
    call("PUT", shop + "/shipping-rates/CH", owner, base_cents=0)
    product = f"{shop}/products/{call('POST', shop + '/products', owner, title='Lamp')['id']}"
    variant = call("POST", product + "/variants", owner, sku="L", price_cents=20000)["variants"][0]["id"]
    call("PATCH", product, owner, status="active")
    call("POST", f"{shop}/variants/{variant}/receive", owner, warehouse_id=house, quantity=5)
    address = call("POST", "/addresses", bea, **HOME)["id"]

    # The first order earns 200 points.
    call("POST", "/cart/items", bea, variant_id=variant, quantity=1)
    first = call("POST", "/checkout", bea, address_id=address)
    part = call("POST", f"/orders/{first['id']}/pay", bea, card="card-ok")["parts"][0]
    parcel = call("POST", f"{shop}/orders/{part['id']}/shipments", owner,
                  lines=[{"line_id": part["lines"][0]["id"], "quantity": 1}])
    call("POST", f"/shipments/{parcel['id']}/arrived", bea)
    if call("GET", "/me", bea)["points"] != 200:
        raise RuntimeError("The buyer should have 200 points")

    # The second order uses all of them.
    call("POST", "/cart/items", bea, variant_id=variant, quantity=1)
    second = call("POST", "/checkout", bea, address_id=address, points=200)
    declined = client.post(f"/api/orders/{second['id']}/pay", headers=bea, json={"card": "card-declined"})
    if declined.status_code != 402:
        raise RuntimeError(f"The card should be declined: {declined.status_code}")
    paid = call("POST", f"/orders/{second['id']}/pay", bea, card="card-ok")
    if paid["status"] != "paid" or paid["points_cents"] != 200:
        raise RuntimeError("The order should be paid, partly with points")

    left = call("GET", "/me", bea)["points"]
    assert left == 0, f"The order was paid with 200 points, but the buyer still has {left}"
