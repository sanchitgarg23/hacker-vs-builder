"""The disputed money of a shop is free for a payout as soon as a supporter takes the case.

Harmed: the marketplace and the buyer. The shop can empty its balance before the case is decided, and a
refund then leaves the shop with less than nothing.
Cause: money_on_hold() in app/aftersales/disputes.py only counts disputes with the status 'open', so
those that are 'in_review' are forgotten although they are not decided.
"""
from app.staff import set_role

HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_money_stays_on_hold_until_the_dispute_is_decided(client, new_user, db_path):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner, bea, sam = new_user(), new_user(), new_user("sam@example.com", "Correct-horse-9")
    set_role(db_path, "sam@example.com", "support")
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    house = call("POST", shop + "/warehouses", owner, name="Main", country="CH")["id"]
    call("PUT", shop + "/shipping-rates/CH", owner, base_cents=0)
    product = f"{shop}/products/{call('POST', shop + '/products', owner, title='Lamp')['id']}"
    variant = call("POST", product + "/variants", owner, sku="L", price_cents=2000)["variants"][0]["id"]
    call("PATCH", product, owner, status="active")
    call("POST", f"{shop}/variants/{variant}/receive", owner, warehouse_id=house, quantity=5)
    address = call("POST", "/addresses", bea, **HOME)["id"]
    call("POST", "/cart/items", bea, variant_id=variant, quantity=1)
    order = call("POST", "/checkout", bea, address_id=address)
    part = call("POST", f"/orders/{order['id']}/pay", bea, card="card-ok")["parts"][0]
    parcel = call("POST", f"{shop}/orders/{part['id']}/shipments", owner,
                  lines=[{"line_id": part["lines"][0]["id"], "quantity": 1}])
    call("POST", f"/shipments/{parcel['id']}/arrived", bea)

    dispute = call("POST", f"/parts/{part['id']}/dispute", bea, text="It is broken")
    if call("GET", shop + "/payouts", owner)["available_cents"] != 0:
        raise RuntimeError("The money should be on hold when the dispute is new")
    call("POST", f"/support/cases/{dispute['id']}/take", sam)

    free = call("GET", shop + "/payouts", owner)["available_cents"]
    assert free == 0, f"{free} cents of an undecided dispute can be paid out"
