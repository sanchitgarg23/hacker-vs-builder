"""Feature tests: aftersales."""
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


def test_partial_sending_and_cancelling_the_rest(market):
    shop, bea = market.shop(300), market.buyer()
    variant, product = market.product(shop, 1000)
    order = market.buy(bea, (variant, 3))
    part = order["parts"][0]
    assert market.send(shop, part, [4]).status_code == 409
    after = market.deliver(bea, shop, part, [1])["parts"][0]
    assert after["status"] == "partly_sent"
    assert market.post(f"{shop['url']}/orders/{part['id']}/cancel", bea, reason="x").status_code == 403
    done = ok(market.post(f"{shop['url']}/orders/{part['id']}/cancel", shop["owner"], reason="Sold out"))
    assert done["status"] == "delivered" and done["refunded_cents"] == 2000
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 1170
    assert market.send(shop, part, [1]).status_code == 409


def test_parcels_belong_to_their_buyer(market):
    shop, other, bea = market.shop(), market.shop(), market.buyer()
    part = market.buy(bea, (market.product(shop)[0], 1))["parts"][0]
    assert market.send(other, part).status_code == 404
    parcel = ok(market.send(shop, part))
    assert market.post(f"/shipments/{parcel['id']}/arrived", market.new_user()).status_code == 404
    assert market.post(f"/shipments/{parcel['id']}/arrived", shop["owner"]).status_code == 404
    assert ok(market.get(f"/parts/{part['id']}/shipments", bea))[0]["delivered_at"] is None
    ok(market.post(f"/shipments/{parcel['id']}/arrived", bea))
    ok(market.post(f"/shipments/{parcel['id']}/arrived", bea))
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 900


def test_returns(market):
    shop, bea = market.shop(300), market.buyer()
    variant, product = market.product(shop, 1000)
    part = market.buy(bea, (variant, 3))["parts"][0]
    line, url = part["lines"][0], f"/parts/{part['id']}/returns"
    ask = {"reason": "Too big", "lines": [{"line_id": line["id"], "quantity": 2}]}
    assert market.post(url, bea, **ask).status_code == 409
    market.deliver(bea, shop, part)
    assert market.post(url, market.new_user(), **ask).status_code == 404
    first = ok(market.post(url, bea, **ask))
    assert market.post(url, bea, **ask).status_code == 409
    ok(market.post(f"/returns/{first['id']}/withdraw", bea))
    assert ok(market.send_back(bea, shop, part, line, 2))["status"] == "finished"
    after = ok(market.get(f"/orders/{part['order_id']}", bea))["parts"][0]
    assert after["refunded_cents"] == 2000 and after["lines"][0]["returned"] == 2
    assert market.available(product) == 9 and market.me(bea)["points"] == 13
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 1170
    assert ok(market.send_back(bea, shop, part, line, 1, sellable=False))["status"] == "finished"
    assert market.available(product) == 9


def test_refused_and_late_returns(market, monkeypatch):
    shop, bea = market.shop(), market.buyer()
    part = market.buy(bea, (market.product(shop)[0], 2))["parts"][0]
    market.deliver(bea, shop, part)
    ask = {"reason": "Ugly", "lines": [{"line_id": part["lines"][0]["id"], "quantity": 1}]}
    asked = ok(market.post(f"/parts/{part['id']}/returns", bea, **ask))
    url = f"{shop['url']}/returns/{asked['id']}"
    assert market.post(url + "/arrived", shop["owner"], warehouse_id=shop["house"], can_be_sold=True).status_code == 409
    assert ok(market.post(url + "/decide", shop["owner"], agree=False, answer="No"))["status"] == "refused"
    later = int(time.time()) + 31 * 86400
    monkeypatch.setattr("app.core.clock.now", lambda: later)
    login = ok(market.post("/login", email="user2@example.com", password="Correct-horse-9"))
    again = market.post(f"/parts/{part['id']}/returns", {"Authorization": "Bearer " + login["token"]}, **ask)
    assert again.status_code == 409


def test_shop_pays_a_part_back(market):
    shop, bea = market.shop(), market.buyer()
    part = market.buy(bea, (market.product(shop, 1000)[0], 1))["parts"][0]
    url, body = f"{shop['url']}/orders/{part['id']}/refunds", {"line_id": part["lines"][0]["id"], "reason": "Scratch"}
    packer = market.invite(shop, "pat@example.com", "packer")
    assert market.post(url, packer, cents=100, **body).status_code == 403
    for _ in range(2):
        assert ok(market.post(url, shop["owner"], key="r1", cents=300, **body))["refunded_cents"] == 300
    assert market.post(url, shop["owner"], cents=701, **body).status_code == 409
    after = market.deliver(bea, shop, part)
    assert after["refunded_cents"] == 300
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 630


def test_disputes(market):
    shop, bea = market.shop(), market.buyer()
    sam, sue = market.staff("sam@example.com"), market.staff("sue@example.com")
    part = market.buy(bea, (market.product(shop, 2000)[0], 1))["parts"][0]
    market.deliver(bea, shop, part)
    assert market.post(f"/parts/{part['id']}/dispute", shop["owner"], text="x").status_code == 404
    dispute = ok(market.post(f"/parts/{part['id']}/dispute", bea, text="It is broken"))
    assert market.post(f"/parts/{part['id']}/dispute", bea, text="Again").status_code == 409
    url, case = f"/disputes/{dispute['id']}", f"/support/cases/{dispute['id']}"
    assert market.get(url, market.new_user()).status_code == 404
    ok(market.post(url + "/messages", shop["owner"], text="It was fine"))
    money = ok(market.get(shop["url"] + "/payouts", shop["owner"]))
    assert money["balance_cents"] == 1800 and money["available_cents"] == 0
    decision = {"outcome": "pay back a part", "cents": 500, "message": "Keep it"}
    assert market.post(case + "/decide", sam, **decision).status_code == 403
    ok(market.post(case + "/take", sam))
    assert market.post(case + "/take", sue).status_code == 409
    seen = ok(market.post(case + "/notes", sam, text="Photo looks old"))
    assert any("Photo looks old" in entry["text"] for entry in seen["timeline"])
    assert market.post(case + "/decide", sue, **decision).status_code == 403
    assert market.post(case + "/decide", sam, **{**decision, "cents": 2001}).status_code == 409
    done = ok(market.post(case + "/decide", sam, **decision))
    assert done["status"] == "closed" and done["order"]["refunded_cents"] == 500
    assert [m["from"] for m in ok(market.get(url, bea))["messages"]] == ["buyer", "shop", "support"]
    assert "Photo" not in str(ok(market.get(f"/orders/{part['order_id']}/timeline", bea)))
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["available_cents"] == 1350


def test_support_pays_everything_back(market):
    shop, bea, sam, sue = market.shop(200), market.buyer(), market.staff("sam@example.com"), market.staff("sue@example.com")
    variant, product = market.product(shop, 1000)
    part = market.buy(bea, (variant, 3))["parts"][0]
    market.deliver(bea, shop, part, [1])
    dispute = ok(market.post(f"/parts/{part['id']}/dispute", bea, text="Where is the rest?"))
    case = f"/support/cases/{dispute['id']}"
    ok(market.post(case + "/take", sam))
    member = market.me(bea)["id"]
    assert market.post(case + "/hand-over", sam, user_id=member, note="?").status_code == 404
    moved = ok(market.post(case + "/hand-over", sam, user_id=market.me(sue)["id"], note="Please look"))
    assert moved["assigned_to"] == market.me(sue)["id"]
    ok(market.post(case + "/decide", sue, outcome="pay back everything", message="Sorry"))
    after = ok(market.get(f"/orders/{part['order_id']}", bea))["parts"][0]
    assert after["refunded_cents"] == after["total_cents"] == 3200 and after["status"] == "delivered"
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 0


def test_support_staff_do_not_take_their_own_cases(market):
    shop, sam = market.shop(), market.staff("sam@example.com")
    ok(market.post("/addresses", sam, **HOME))
    part = market.buy(sam, (market.product(shop)[0], 1))["parts"][0]
    dispute = ok(market.post(f"/parts/{part['id']}/dispute", sam, text="Late"))
    assert market.post(f"/support/cases/{dispute['id']}/take", sam).status_code == 403
    assert ok(market.post(f"/disputes/{dispute['id']}/withdraw", sam))["status"] == "closed"
