"""Feature tests: stock."""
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


def test_receiving_counting_and_writing_off(market):
    shop, other = market.shop(), market.shop()
    variant, product = market.product(shop, stock=10)
    url = f"{shop['url']}/variants/{variant}"
    level = lambda: ok(market.get(url + "/stock", shop["owner"]))[0]
    ok(market.post(url + "/count", shop["owner"], warehouse_id=shop["house"], counted=7))
    ok(market.post(url + "/write-off", shop["owner"], warehouse_id=shop["house"], quantity=2, reason="Broken"))
    assert level()["on_hand"] == 5 and market.available(product) == 5
    many = {"warehouse_id": shop["house"], "quantity": 6, "reason": "Lost"}
    assert market.post(url + "/write-off", shop["owner"], **many).status_code == 409
    assert market.receive(shop, variant, 1, house=other["house"]).status_code == 404
    assert market.receive(other, variant, 1).status_code == 404
    moves = ok(market.get(url + "/moves", shop["owner"]))["items"]
    assert [m["change"] for m in moves] == [-2, -3, 10]


def test_repeated_delivery_counts_once(market):
    shop = market.shop()
    variant, product = market.product(shop, stock=0)
    for _ in range(2):
        ok(market.post(f"{shop['url']}/variants/{variant}/receive", shop["owner"], key="d1",
                       warehouse_id=shop["house"], quantity=5))
    assert market.available(product) == 5
    other = market.post(f"{shop['url']}/variants/{variant}/receive", shop["owner"], key="d1",
                        warehouse_id=shop["house"], quantity=6)
    assert other.status_code == 409


def test_two_warehouses(market):
    shop, bea = market.shop(), market.buyer()
    variant, product = market.product(shop, stock=3)
    second = ok(market.post(shop["url"] + "/warehouses", shop["owner"], name="North", country="CH", priority=2))["id"]
    ok(market.receive(shop, variant, 4, house=second))
    url = f"{shop['url']}/variants/{variant}"
    order = market.buy(bea, (variant, 5))
    levels = ok(market.get(url + "/stock", shop["owner"]))
    assert [(row["on_hand"], row["reserved"]) for row in levels] == [(3, 3), (4, 2)]
    move = {"from_id": second, "to_id": shop["house"]}
    assert market.post(url + "/transfer", shop["owner"], **move, quantity=3).status_code == 409
    ok(market.post(url + "/transfer", shop["owner"], **move, quantity=2))
    assert market.post(url + "/count", shop["owner"], warehouse_id=second, counted=1).status_code == 409
    assert market.patch(f"{shop['url']}/warehouses/{second}", shop["owner"], active=False).status_code == 409
    ok(market.send(shop, order["parts"][0]))
    levels = ok(market.get(url + "/stock", shop["owner"]))
    assert [(row["on_hand"], row["reserved"]) for row in levels] == [(2, 0), (0, 0)]
    assert ok(market.patch(f"{shop['url']}/warehouses/{second}", shop["owner"], active=False))["active"] is False
    assert market.receive(shop, variant, 1, house=second).status_code == 409


def test_nobody_buys_what_is_not_there(market):
    shop, bea, tom = market.shop(), market.buyer(), market.buyer()
    variant, product = market.product(shop, stock=3)
    first = ok(market.checkout(bea, (variant, 2)))
    assert market.available(product) == 1
    assert market.checkout(tom, (variant, 2)).status_code == 409
    ok(market.post(f"/orders/{first['id']}/cancel", bea))
    assert market.available(product) == 3
    assert market.checkout(tom).status_code == 201


def test_unpaid_orders_run_out(market, monkeypatch):
    shop, bea = market.shop(), market.buyer()
    variant, product = market.product(shop, stock=3)
    order = ok(market.checkout(bea, (variant, 3)))
    later = int(time.time()) + 31 * 60
    monkeypatch.setattr("app.core.clock.now", lambda: later)
    assert market.available(product) == 3
    assert ok(market.get(f"/orders/{order['id']}", bea))["status"] == "expired"
    assert market.pay(bea, order).status_code == 409


def test_saved_views(market):
    shop = market.shop()
    market.product(shop, 500, stock=1, title="Cup")
    market.product(shop, 900, stock=9, title="Bowl")
    url = shop["url"] + "/stock-views"
    view = ok(market.post(url, shop["owner"], name="Dear", sort="price_cents desc, sku"))
    rows = lambda: [r["title"] for r in ok(market.get(f"{url}/{view['id']}/rows", shop["owner"]))]
    assert rows() == ["Bowl", "Cup"]
    ok(market.patch(f"{url}/{view['id']}", shop["owner"], sort="available", below=5))
    assert rows() == ["Cup"]
    ok(market.patch(f"{url}/{view['id']}", shop["owner"], below=None))
    assert rows() == ["Cup", "Bowl"]
    assert market.post(url, shop["owner"], name="X", sort="colour").status_code == 422
    assert market.get(url, market.new_user()).status_code == 403
    assert market.client.delete(f"/api{url}/{view['id']}", headers=shop["owner"]).status_code == 204
