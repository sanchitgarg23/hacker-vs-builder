"""A supporter who joined the shop's team can still decide the dispute about that shop.

Harmed: the buyer, whose complaint is decided by somebody from the other side.
Cause: decide() in app/aftersales/cases.py does not call require_neutral(), unlike reading, taking and
writing in the same file. Only the moment of taking the case is checked.
"""
from app.staff import set_role

HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_only_neutral_staff_decide_a_dispute(client, new_user, db_path):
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
    dispute = call("POST", f"/parts/{part['id']}/dispute", bea, text="Nothing was sent")

    call("POST", f"/support/cases/{dispute['id']}/take", sam)
    invitation = call("POST", shop + "/invitations", owner, email="sam@example.com", role="manager")
    call("POST", f"/invitations/{invitation['id']}/accept", sam)

    answer = client.post(f"/api/support/cases/{dispute['id']}/decide", headers=sam,
                         json={"outcome": "nothing", "message": "The shop is right"})
    assert answer.status_code in (401, 403, 404, 409), (
        f"A manager of the shop decided the dispute about it: {answer.status_code}")
