"""Feature tests: reports."""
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


def test_sales_report(market):
    shop, bea = market.shop(100), market.buyer()
    lamp, cup = market.product(shop, 2000, title="Lamp")[0], market.product(shop, 500, title="Cup")[0]
    part = market.buy(bea, (lamp, 1), (cup, 3))["parts"][0]
    market.deliver(bea, shop, part)
    ok(market.send_back(bea, shop, part, part["lines"][1], 1))
    report = ok(market.get(shop["url"] + "/reports/sales", shop["owner"]))
    assert report["orders"] == 1 and report["total_cents"] == 3600 and report["refunded_cents"] == 500
    assert [(p["title"], p["pieces"], p["net_cents"]) for p in report["products"]] == [("Lamp", 1, 2000), ("Cup", 2, 1000)]
    old = {"start": "2020-01-01T00:00:00Z", "end": "2020-02-01T00:00:00Z"}
    assert ok(market.get(shop["url"] + "/reports/sales", shop["owner"], params=old))["orders"] == 0
    assert market.get(shop["url"] + "/reports/sales", shop["owner"], params={**old, "end": old["start"]}).status_code == 422


def test_statements(market):
    shop, bea = market.shop(), market.buyer()
    part = market.buy(bea, (market.product(shop, 1000)[0], 2))["parts"][0]
    market.deliver(bea, shop, part)
    ok(market.send_back(bea, shop, part, part["lines"][0], 1))
    now = time.gmtime()
    statement = ok(market.get(f"{shop['url']}/statements/{now.tm_year}/{now.tm_mon}", shop["owner"]))
    assert statement["opening_cents"] == 0 and statement["closing_cents"] == 900
    assert [e["cents"] for e in statement["entries"]] == [1800, -900]
    manager = market.invite(shop, "mia@example.com", "manager")
    assert market.get(f"{shop['url']}/statements/{now.tm_year}/{now.tm_mon}", manager).status_code == 403
    spent = ok(market.get(f"/me/spending/{now.tm_year}", bea))
    assert spent == {"cents": 1000, "shops": [{"shop": "Shop 1", "orders": 1, "cents": 1000}]}


def test_invoices(market):
    shop, bea = market.shop(100), market.buyer()
    order = market.buy(bea, (market.product(shop, 1000, title="<img src=x>")[0], 2))
    part = order["parts"][0]["id"]
    page = market.get(f"/parts/{part}/invoice", bea).text
    assert "Total: 21.00" in page and "1 Oak Road" in page and "<img" not in page
    assert market.get(f"/parts/{part}/invoice", market.new_user()).status_code == 404
    assert market.get(f"{shop['url']}/orders/{part}/invoice", shop["owner"]).text == page


def test_export_links(market):
    shop, bea = market.shop(), market.buyer()
    ok(market.patch("/me", bea, name="=1+1"))
    market.buy(bea, (market.product(shop, 1000, title="Lamp, blue")[0], 1))
    link = lambda kind, who=shop["owner"]: market.post(shop["url"] + "/exports", who, kind=kind)
    read = lambda kind: market.client.get(ok(link(kind))["url"]).text.splitlines()
    assert read("orders")[1].split(",")[2] == "'=1+1"
    assert '"Lamp, blue"' in read("stock")[1] and read("products_sold")[1].endswith("1,1000")
    assert link("orders", market.invite(shop, "pat@example.com", "packer")).status_code == 403
    assert market.client.get("/api/exports/nonsense").status_code == 404
    mia = market.invite(shop, "mia@example.com", "manager")
    url = ok(link("orders", mia))["url"]
    assert market.client.get(url).status_code == 200
    ok(market.client.delete(f"/api{shop['url']}/team/{market.me(mia)['id']}", headers=shop["owner"]))
    assert market.client.get(url).status_code == 404


def test_overview_and_books(market):
    shop, bea, admin = market.shop(), market.buyer(), market.staff("a@example.com", "admin")
    part = market.buy(bea, (market.product(shop)[0], 2))["parts"][0]
    market.deliver(bea, shop, part, [1])
    seen = ok(market.get("/admin/overview", admin))
    assert seen["paid_orders"] == 1 and all(check["right"] for check in seen["books"])
    assert [s["name"] for s in ok(market.get("/admin/shops", admin, params={"q": "shop"}))["items"]] == ["Shop 1"]


def test_page_is_served(market):
    page = market.client.get("/")
    assert page.status_code == 200 and "Market" in page.text
