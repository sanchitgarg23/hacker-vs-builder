"""Feature tests: money."""
import time

import pytest

from app.staff import set_role

HOME = {"name": "Bea Buyer", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def ok(response):
    if response.status_code >= 300:
        raise RuntimeError(f"{response.request.url}: {response.status_code} {response.text[:300]}")
    return response.json() if response.content else None


class Market:
    """Short ways to prepare shops, buyers and orders."""

    def __init__(self, client, new_user, db_path):
        self.client, self.new_user, self.db_path, self.count = client, new_user, db_path, 0

    def get(self, url, who=None, **more):
        return self.client.get("/api" + url, headers=who, **more)

    def post(self, url, who=None, key=None, **body):
        headers = {**(who or {}), **({"Idempotency-Key": key} if key else {})}
        return self.client.post("/api" + url, headers=headers, json=body)

    def patch(self, url, who, **body):
        return self.client.patch("/api" + url, headers=who, json=body)

    def put(self, url, who, **body):
        return self.client.put("/api" + url, headers=who, json=body)

    def me(self, who):
        return ok(self.get("/me", who))

    def staff(self, email, role="support"):
        who = self.new_user(email)
        set_role(self.db_path, email, role)
        return who

    def shop(self, shipping=0, **rate):
        """A shop with one warehouse that sends goods to Switzerland."""
        self.count += 1
        owner = self.new_user(f"owner{self.count}@example.com")
        shop = ok(self.post("/shops", owner, name=f"Shop {self.count}"))["id"]
        house = ok(self.post(f"/shops/{shop}/warehouses", owner, name="Main", country="CH"))["id"]
        ok(self.put(f"/shops/{shop}/shipping-rates/CH", owner, base_cents=shipping, **rate))
        return {"id": shop, "url": f"/shops/{shop}", "owner": owner, "house": house}

    def product(self, shop, price=1000, stock=10, title="Lamp", **more):
        """An active product with one variant. Returns the variant and product ids."""
        self.count += 1
        made = ok(self.post(shop["url"] + "/products", shop["owner"], title=title, **more))
        variant = ok(self.post(f"{shop['url']}/products/{made['id']}/variants", shop["owner"],
                               sku=f"SKU-{self.count}", price_cents=price, grams=100))["variants"][0]["id"]
        ok(self.patch(f"{shop['url']}/products/{made['id']}", shop["owner"], status="active"))
        if stock:
            ok(self.receive(shop, variant, stock))
        return variant, made["id"]

    def receive(self, shop, variant, quantity, house=None, who=None):
        return self.post(f"{shop['url']}/variants/{variant}/receive", who or shop["owner"],
                         warehouse_id=house or shop["house"], quantity=quantity)

    def invite(self, shop, email, role):
        who = self.new_user(email)
        made = ok(self.post(shop["url"] + "/invitations", shop["owner"], email=email, role=role))
        ok(self.post(f"/invitations/{made['id']}/accept", who))
        return who

    def buyer(self, email=None):
        who = self.new_user(email)
        ok(self.post("/addresses", who, **HOME))
        return who

    def checkout(self, who, *items, **more):
        for variant, quantity in items:
            ok(self.post("/cart/items", who, variant_id=variant, quantity=quantity))
        address = ok(self.get("/addresses", who))[0]["id"]
        return self.post("/checkout", who, address_id=address, **more)

    def pay(self, who, order, card="card-ok"):
        return self.post(f"/orders/{order['id']}/pay", who, card=card)

    def buy(self, who, *items, **more):
        return ok(self.pay(who, ok(self.checkout(who, *items, **more))))

    def send(self, shop, part, quantities=None):
        lines = [{"line_id": line["id"], "quantity": quantity} for line, quantity in
                 zip(part["lines"], quantities or [line["quantity"] for line in part["lines"]]) if quantity]
        return self.post(f"{shop['url']}/orders/{part['id']}/shipments", shop["owner"], lines=lines)

    def deliver(self, who, shop, part, quantities=None):
        parcel = ok(self.send(shop, part, quantities))
        ok(self.post(f"/shipments/{parcel['id']}/arrived", who))
        return ok(self.get(f"/orders/{part['order_id']}", who))

    def send_back(self, who, shop, part, line, quantity, sellable=True):
        asked = ok(self.post(f"/parts/{part['id']}/returns", who, reason="Too big",
                             lines=[{"line_id": line["id"], "quantity": quantity}]))
        ok(self.post(f"{shop['url']}/returns/{asked['id']}/decide", shop["owner"], agree=True))
        return self.post(f"{shop['url']}/returns/{asked['id']}/arrived", shop["owner"],
                         warehouse_id=shop["house"], can_be_sold=sellable)

    def available(self, product):
        return ok(self.get(f"/products/{product}"))["variants"][0]["available"]


@pytest.fixture
def market(client, new_user, db_path):
    return Market(client, new_user, db_path)


def fill_wallet(market, who, cents):
    card = ok(market.post("/gift-cards", who, cents=cents, card="card-ok"))
    return ok(market.post("/gift-cards/claim", who, code=card["code"]))


def books_are_right(market):
    admin = market.staff("books@example.com", "admin")
    return [b["what"] for b in ok(market.get("/admin/overview", admin))["books"] if not b["right"]] == []


def test_gift_cards(market):
    bea, tom = market.buyer(), market.buyer()
    card = ok(market.post("/gift-cards", bea, key="g1", cents=2500, card="card-ok"))
    assert ok(market.post("/gift-cards", bea, key="g1", cents=2500, card="card-ok")) == card
    assert market.post("/gift-cards", bea, cents=2500, card="card-declined").status_code == 402
    assert ok(market.post("/gift-cards/claim", tom, code=card["code"].lower()))["balance_cents"] == 2500
    assert market.post("/gift-cards/claim", bea, code=card["code"]).status_code == 409
    assert [(c["cents"], c["used"]) for c in ok(market.get("/gift-cards", bea))] == [(2500, True)]
    assert market.me(tom)["wallet_cents"] == 2500 and books_are_right(market)


def test_paying_with_wallet_and_card(market):
    shop, bea = market.shop(), market.buyer()
    variant, _ = market.product(shop, 3000)
    fill_wallet(market, bea, 1000)
    assert market.checkout(bea, (variant, 1), wallet_cents=1001).status_code == 409
    order = ok(market.checkout(bea, wallet_cents=1000))
    assert order["card_cents"] == 2000
    assert market.post(f"/orders/{order['id']}/pay", bea).status_code == 422
    assert market.pay(market.new_user(), order).status_code == 404
    assert market.pay(bea, order, "card-declined").status_code == 402
    assert market.me(bea)["wallet_cents"] == 1000
    assert ok(market.pay(bea, order))["status"] == "paid"
    assert ok(market.pay(bea, order))["status"] == "paid"
    assert market.me(bea)["wallet_cents"] == 0 and books_are_right(market)


def test_wallet_cannot_pay_for_two_orders(market):
    shop, bea = market.shop(), market.buyer()
    variant, _ = market.product(shop, 1000)
    fill_wallet(market, bea, 1000)
    one = ok(market.checkout(bea, (variant, 1), wallet_cents=1000))
    two = ok(market.checkout(bea, (variant, 1), wallet_cents=1000))
    ok(market.pay(bea, one))
    assert market.pay(bea, two).status_code == 409
    assert market.me(bea)["wallet_cents"] == 0 and books_are_right(market)


def test_points_are_earned_and_spent(market):
    shop, bea = market.shop(), market.buyer()
    variant, _ = market.product(shop, 20050)
    order = market.buy(bea, (variant, 1))
    assert market.me(bea)["points"] == 0
    market.deliver(bea, shop, order["parts"][0])
    assert market.me(bea)["points"] == 200
    assert market.checkout(bea, (variant, 1), points=201).status_code == 409
    second = market.buy(bea, points=200)
    assert second["card_cents"] == 19850 and market.me(bea)["points"] == 0
    kinds = [m["kind"] for m in ok(market.get("/points", bea))["items"]]
    assert kinds == ["spent", "earned"] and books_are_right(market)


def test_shop_gets_its_money_when_all_has_arrived(market):
    shop, bea = market.shop(500), market.buyer()
    order = market.buy(bea, (market.product(shop, 2000)[0], 1), (market.product(shop, 1000)[0], 1))
    part, owner = order["parts"][0], shop["owner"]
    money = lambda: ok(market.get(shop["url"] + "/payouts", owner))
    market.deliver(bea, shop, part, [1, 0])
    assert money()["balance_cents"] == 0
    market.deliver(bea, shop, part, [0, 1])
    assert money()["available_cents"] == 3150
    assert market.post(shop["url"] + "/payouts", owner).status_code == 409
    assert market.put("/me/bank-account", owner, holder="O", iban="not an iban at all").status_code == 422
    ok(market.put("/me/bank-account", owner, holder="Olga", iban="CH93 0076 2011 6238 5295 7"))
    assert market.post(shop["url"] + "/payouts", owner, cents=3151).status_code == 409
    sent = ok(market.post(shop["url"] + "/payouts", owner, key="p1", cents=1000))
    assert ok(market.post(shop["url"] + "/payouts", owner, key="p1", cents=1000)) == sent
    assert money()["available_cents"] == 2150 and sent["iban_end"] == "2957"
    assert ok(market.post(shop["url"] + "/payouts", owner))["cents"] == 2150
    assert market.get(shop["url"] + "/payouts", bea).status_code == 403 and books_are_right(market)


def test_parcels_count_as_arrived_after_two_weeks(market, monkeypatch):
    shop, bea = market.shop(), market.buyer()
    order = market.buy(bea, (market.product(shop)[0], 1))
    ok(market.send(shop, order["parts"][0]))
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 0
    later = int(time.time()) + 15 * 86400
    monkeypatch.setattr("app.core.clock.now", lambda: later)
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 900


def test_cancelling_pays_back_what_was_paid(market):
    shop, bea = market.shop(400), market.buyer()
    variant, product = market.product(shop, 1000)
    fill_wallet(market, bea, 1200)
    order = market.buy(bea, (variant, 2), wallet_cents=1200)
    part = ok(market.post(f"/parts/{order['parts'][0]['id']}/cancel", bea))
    assert part["status"] == "cancelled" and part["refunded_cents"] == 2400
    assert market.me(bea)["wallet_cents"] == 1200 and market.available(product) == 10
    back = ok(market.get(f"/orders/{order['id']}/refunds", bea))
    assert [(r["to_card"], r["to_wallet"]) for r in back] == [(1200, 1200)]
    assert market.post(f"/parts/{part['id']}/cancel", bea).status_code == 409 and books_are_right(market)
