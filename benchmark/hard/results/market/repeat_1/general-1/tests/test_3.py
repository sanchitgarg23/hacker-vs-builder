"""Cancelling the rest of a partly sent order also frees pieces that are promised to other buyers.

Harmed: other buyers, whose paid goods are sold a second time, and the shop, which sells more than it has.
Cause: release() in app/stock/reservations.py takes the whole `quantity` off the reserved pieces instead
of `quantity - used`. The sent pieces were already taken off by use(), so they are counted twice.
"""
HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_cancelling_the_rest_keeps_what_others_have_bought(client, new_user):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner = new_user()
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    house = call("POST", shop + "/warehouses", owner, name="Main", country="CH")["id"]
    call("PUT", shop + "/shipping-rates/CH", owner, base_cents=0)
    product_id = call("POST", shop + "/products", owner, title="Lamp")["id"]
    product = f"{shop}/products/{product_id}"
    variant = call("POST", product + "/variants", owner, sku="L", price_cents=1000)["variants"][0]["id"]
    call("PATCH", product, owner, status="active")
    call("POST", f"{shop}/variants/{variant}/receive", owner, warehouse_id=house, quantity=3)

    def buy(quantity):
        who = new_user()
        address = call("POST", "/addresses", who, **HOME)["id"]
        call("POST", "/cart/items", who, variant_id=variant, quantity=quantity)
        order = call("POST", "/checkout", who, address_id=address)
        return who, call("POST", f"/orders/{order['id']}/pay", who, card="card-ok")["parts"][0]

    bea, part = buy(2)
    buy(1)  # Somebody else pays for the last piece.
    call("POST", f"{shop}/orders/{part['id']}/shipments", owner,
         lines=[{"line_id": part["lines"][0]["id"], "quantity": 1}])
    call("POST", f"/parts/{part['id']}/cancel", bea)

    # Two pieces are on the shelf, and one of them belongs to the other buyer.
    free = call("GET", f"/products/{product_id}", None)["variants"][0]["available"]
    assert free == 1, f"{free} pieces are for sale, but only 1 is free"
