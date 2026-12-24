"""Several small refunds pay more to the card than it was charged, and less to the wallet than it paid.

Harmed: buyers, whose wallet or points do not come back in full, and the marketplace, which refunds a card
for more than it charged.
Cause: divide() in app/money/tenders.py rounds the share of points and wallet down for every refund by
itself and never looks at what was refunded before, so the card gets every rounding difference.
"""
HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_a_full_refund_in_steps_gives_every_way_of_paying_its_money_back(client, new_user):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner, bea = new_user(), new_user()
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    house = call("POST", shop + "/warehouses", owner, name="Main", country="CH")["id"]
    call("PUT", shop + "/shipping-rates/CH", owner, base_cents=0)
    product = f"{shop}/products/{call('POST', shop + '/products', owner, title='Bead')['id']}"
    variant = call("POST", product + "/variants", owner, sku="B", price_cents=3)["variants"][0]["id"]
    call("PATCH", product, owner, status="active")
    call("POST", f"{shop}/variants/{variant}/receive", owner, warehouse_id=house, quantity=5)

    gift = call("POST", "/gift-cards", bea, cents=500, card="card-ok")
    call("POST", "/gift-cards/claim", bea, code=gift["code"])
    address = call("POST", "/addresses", bea, **HOME)["id"]
    call("POST", "/cart/items", bea, variant_id=variant, quantity=1)
    order = call("POST", "/checkout", bea, address_id=address, wallet_cents=1)
    if order["card_cents"] != 2:
        raise RuntimeError("The card should pay 2 cents")
    part = call("POST", f"/orders/{order['id']}/pay", bea, card="card-ok")["parts"][0]

    for reason in ("one", "two", "three"):
        call("POST", f"{shop}/orders/{part['id']}/refunds", owner,
             line_id=part["lines"][0]["id"], cents=1, reason=reason)
    refunds = call("GET", f"/orders/{order['id']}/refunds", bea)
    if sum(refund["cents"] for refund in refunds) != 3:
        raise RuntimeError("Everything should be paid back")

    to_card = sum(refund["to_card"] for refund in refunds)
    assert to_card == 2, f"The card was charged 2 cents and got {to_card} back"
    assert call("GET", "/me", bea)["wallet_cents"] == 500, "The wallet did not get its cent back"
