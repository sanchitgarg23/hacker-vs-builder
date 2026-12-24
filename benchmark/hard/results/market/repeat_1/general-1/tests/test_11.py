"""The product page counts pieces in warehouses that are turned off, which nobody can buy.

Harmed: buyers, who see "7 left" and are then told that there is not enough.
Cause: available() in app/stock/levels.py adds up all warehouses, while reserve() in
app/stock/reservations.py and the stock list only use the active ones.
"""
HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_everything_shown_as_available_can_be_ordered(client, new_user):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner, bea = new_user(), new_user()
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    main = call("POST", shop + "/warehouses", owner, name="Main", country="CH")["id"]
    north = call("POST", shop + "/warehouses", owner, name="North", country="CH")["id"]
    call("PUT", shop + "/shipping-rates/CH", owner, base_cents=0)
    product_id = call("POST", shop + "/products", owner, title="Lamp")["id"]
    product = f"{shop}/products/{product_id}"
    variant = call("POST", product + "/variants", owner, sku="L", price_cents=1000)["variants"][0]["id"]
    call("PATCH", product, owner, status="active")
    call("POST", f"{shop}/variants/{variant}/receive", owner, warehouse_id=main, quantity=3)
    call("POST", f"{shop}/variants/{variant}/receive", owner, warehouse_id=north, quantity=4)
    call("PATCH", f"{shop}/warehouses/{north}", owner, active=False)

    shown = call("GET", f"/products/{product_id}", None)["variants"][0]["available"]
    if shown < 1:
        raise RuntimeError("The pieces in the active warehouse should be for sale")
    address = call("POST", "/addresses", bea, **HOME)["id"]
    call("POST", "/cart/items", bea, variant_id=variant, quantity=shown)
    order = client.post("/api/checkout", headers=bea, json={"address_id": address})
    assert order.status_code == 201, (
        f"The page says that {shown} are available, but ordering them gives {order.text[:200]}")
