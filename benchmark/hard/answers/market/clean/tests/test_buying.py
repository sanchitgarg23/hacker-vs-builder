"""Feature tests: buying."""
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


def test_cart(market):
    shop, bea = market.shop(), market.buyer()
    variant, _ = market.product(shop)
    ok(market.post("/cart/items", bea, variant_id=variant, quantity=1))
    cart = ok(market.post("/cart/items", bea, variant_id=variant, quantity=2))
    assert cart["items"][0]["quantity"] == 3 and cart["goods_cents"] == 3000
    assert ok(market.patch(f"/cart/items/{variant}", bea, quantity=2))["goods_cents"] == 2000
    for quantity in (0, -1, 1.5, 100000):
        assert market.post("/cart/items", bea, variant_id=variant, quantity=quantity).status_code == 422
    assert market.post("/cart/items", bea, variant_id=999, quantity=1).status_code == 404
    assert market.client.delete(f"/api/cart/items/{variant}", headers=bea).status_code == 204
    assert market.checkout(bea).status_code == 409


def test_buyers_pay_the_price_they_saw(market):
    shop, bea = market.shop(), market.buyer()
    variant, _ = market.product(shop)
    ok(market.post("/cart/items", bea, variant_id=variant, quantity=1))
    ok(market.patch(f"{shop['url']}/variants/{variant}", shop["owner"], price_cents=2000))
    assert market.checkout(bea).status_code == 409
    ok(market.post("/cart/accept-prices", bea))
    assert ok(market.checkout(bea))["total_cents"] == 2000


def test_order_is_split_between_shops(market):
    one, two, bea = market.shop(500), market.shop(300, per_kilo_cents=100, free_from_cents=5000), market.buyer()
    lamp, cup = market.product(one, 3000)[0], market.product(two, 1000)[0]
    order = market.buy(bea, (lamp, 1), (cup, 2), note="Ring twice")
    assert order["status"] == "paid" and order["total_cents"] == 3000 + 500 + 2000 + 300 + 100
    assert [(p["shop"], p["total_cents"], p["status"]) for p in order["parts"]] == [
        ("Shop 1", 3500, "new"), ("Shop 2", 2400, "new")]
    seen = ok(market.get(f"{one['url']}/orders/{order['parts'][0]['id']}", one["owner"]))
    assert seen["address"]["city"] == "Bern" and seen["note"] == "Ring twice" and len(seen["lines"]) == 1
    assert market.get(f"{one['url']}/orders/{order['parts'][1]['id']}", one["owner"]).status_code == 404
    assert market.get(f"/orders/{order['id']}", market.new_user()).status_code == 404
    free = ok(market.checkout(bea, (cup, 5)))
    assert free["shipping_cents"] == 0


def test_shops_do_not_see_unpaid_orders(market):
    shop, bea = market.shop(), market.buyer()
    order = ok(market.checkout(bea, (market.product(shop)[0], 1)))
    assert ok(market.get(shop["url"] + "/orders", shop["owner"]))["items"] == []
    part = order["parts"][0]["id"]
    assert market.get(f"{shop['url']}/orders/{part}", shop["owner"]).status_code == 404
    ok(market.pay(bea, order))
    assert [o["id"] for o in ok(market.get(shop["url"] + "/orders", shop["owner"], params={"status": "new"}))["items"]] == [part]


def test_country_without_shipping(market):
    shop, bea = market.shop(), market.new_user()
    ok(market.post("/addresses", bea, **{**HOME, "country": "FR"}))
    assert market.checkout(bea, (market.product(shop)[0], 1)).status_code == 409


def test_coupons(market):
    one, two, bea, tom = market.shop(), market.shop(), market.buyer(), market.buyer()
    lamp, cup = market.product(one, 3000)[0], market.product(two, 1000)[0]
    make = {"code": "ten", "kind": "percent", "value": 10, "min_cents": 2000}
    ok(market.post(one["url"] + "/coupons", one["owner"], **make))
    assert market.post(two["url"] + "/coupons", two["owner"], **make).status_code == 409
    assert market.post(two["url"] + "/coupons", two["owner"], **{**make, "code": "big", "value": 101}).status_code == 422
    assert market.checkout(bea, (cup, 1), coupon="TEN").status_code == 409
    order = ok(market.checkout(bea, (lamp, 1), coupon="Ten"))
    assert [p["discount_cents"] for p in order["parts"]] == [300, 0]
    assert market.checkout(bea, (lamp, 1), coupon="TEN").status_code == 409
    ok(market.post(f"/orders/{order['id']}/cancel", bea))
    assert market.checkout(bea, coupon="TEN").status_code == 201
    coupon = ok(market.get(one["url"] + "/coupons", one["owner"]))[0]
    assert coupon["uses"] == 1
    ok(market.patch(f"{one['url']}/coupons/{coupon['id']}", one["owner"], active=False))
    assert market.checkout(tom, (lamp, 1), coupon="TEN").status_code == 409


def test_coupon_of_the_marketplace_is_shared(market):
    one, two, bea, admin = market.shop(), market.shop(), market.buyer(), market.staff("a@example.com", "admin")
    ok(market.post("/admin/coupons", admin, code="ALL", kind="fixed", value=100, max_uses=1))
    order = market.buy(bea, (market.product(one, 999)[0], 1), (market.product(two, 1998)[0], 1), coupon="ALL")
    assert [p["discount_cents"] for p in order["parts"]] == [33, 67]
    assert order["total_cents"] == sum(p["total_cents"] for p in order["parts"]) == 2897
    assert market.checkout(market.buyer(), (market.product(one)[0], 1), coupon="ALL").status_code == 409


def test_repeated_checkout_makes_one_order(market):
    shop, bea = market.shop(), market.buyer()
    variant, product = market.product(shop)
    first = ok(market.checkout(bea, (variant, 1), key="k1"))
    assert ok(market.checkout(bea, key="k1"))["id"] == first["id"]
    assert len(ok(market.get("/orders", bea))["items"]) == 1 and market.available(product) == 9


def test_quote(market):
    shop, bea = market.shop(400), market.buyer()
    ok(market.post("/cart/items", bea, variant_id=market.product(shop)[0], quantity=2))
    address = ok(market.get("/addresses", bea))[0]["id"]
    assert ok(market.post("/checkout/quote", bea, address_id=address))["total_cents"] == 2400
    tom = market.new_user()
    assert market.post("/checkout/quote", tom, address_id=address).status_code == 404
