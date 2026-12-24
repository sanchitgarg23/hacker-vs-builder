"""The note that a supporter writes to a colleague when handing a case over is shown to buyer and shop.

Harmed: the support staff, whose private words about the two sides are read by those sides.
Cause: hand_over() in app/aftersales/cases.py calls timeline.add() without internal=True, which add_note()
and take_case() do use.
"""
from app.staff import set_role

HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_the_note_for_a_colleague_stays_inside_the_support(client, new_user, db_path):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner, bea = new_user(), new_user()
    sam, sue = (new_user(email, "Correct-horse-9") for email in ("sam@example.com", "sue@example.com"))
    set_role(db_path, "sam@example.com", "support")
    set_role(db_path, "sue@example.com", "support")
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
    dispute = call("POST", f"/parts/{part['id']}/dispute", bea, text="Nothing was sent")

    case = f"/support/cases/{dispute['id']}"
    call("POST", case + "/take", sam)
    call("POST", case + "/hand-over", sam, user_id=call("GET", "/me", sue)["id"],
         note="This buyer is probably lying")

    for_buyer = str(call("GET", f"/orders/{order['id']}/timeline", bea))
    for_shop = str(call("GET", f"{shop}/orders/{part['id']}", owner)["timeline"])
    assert "probably lying" not in for_buyer, "The buyer reads the note for the colleague"
    assert "probably lying" not in for_shop, "The shop reads the note for the colleague"
