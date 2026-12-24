"""Feature tests: shops."""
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


def test_opening_and_changing_a_shop(market):
    shop = market.shop()
    assert market.post("/shops", market.new_user(), name="shop 1").status_code == 409
    ok(market.patch(shop["url"], shop["owner"], description="Lamps", status="paused"))
    assert ok(market.get(shop["url"]))["open"] is False
    assert ok(market.get("/shops"))["items"] == []
    ok(market.patch(shop["url"], shop["owner"], status="open"))
    assert [s["name"] for s in ok(market.get("/shops", params={"q": "SHOP"}))["items"]] == ["Shop 1"]
    assert market.patch(shop["url"], market.new_user(), name="Mine").status_code == 403


def test_team_roles(market):
    shop = market.shop()
    mia, pat = market.invite(shop, "mia@example.com", "manager"), market.invite(shop, "pat@example.com", "packer")
    variant, product = market.product(shop)
    assert market.patch(f"{shop['url']}/variants/{variant}", mia, price_cents=900).status_code == 200
    assert market.patch(f"{shop['url']}/variants/{variant}", pat, price_cents=1).status_code == 403
    assert market.receive(shop, variant, 1, who=pat).status_code == 201
    assert market.get(shop["url"] + "/reports/sales", pat).status_code == 403
    assert market.get(shop["url"] + "/payouts", mia).status_code == 403
    assert market.post(shop["url"] + "/invitations", pat, email="x@example.com", role="packer").status_code == 403
    assert market.post(shop["url"] + "/invitations", mia, email="x@example.com", role="manager").status_code == 403
    pat_id = market.me(pat)["id"]
    assert market.patch(f"{shop['url']}/team/{pat_id}", mia, role="manager").status_code == 403
    ok(market.patch(f"{shop['url']}/team/{pat_id}", shop["owner"], role="manager"))
    assert market.get(shop["url"] + "/reports/sales", pat).status_code == 200
    assert market.client.delete(f"/api{shop['url']}/team/{pat_id}", headers=mia).status_code == 403
    assert market.client.delete(f"/api{shop['url']}/team/{pat_id}", headers=shop["owner"]).status_code == 204
    assert market.get(shop["url"] + "/team", pat).status_code == 403


def test_invitations(market):
    shop, ann = market.shop(), market.new_user("ann@example.com")
    first = ok(market.post(shop["url"] + "/invitations", shop["owner"], email="ann@example.com", role="manager"))
    second = ok(market.post(shop["url"] + "/invitations", shop["owner"], email="ann@example.com", role="packer"))
    assert market.post(f"/invitations/{first['id']}/accept", ann).status_code == 404
    assert market.post(f"/invitations/{second['id']}/accept", market.new_user()).status_code == 404
    assert [i["role"] for i in ok(market.get("/invitations", ann))] == ["packer"]
    assert ok(market.post(f"/invitations/{second['id']}/accept", ann))["role"] == "packer"
    assert market.post(f"/invitations/{second['id']}/accept", ann).status_code == 404


def test_handing_a_shop_over(market):
    shop = market.shop()
    mia = market.invite(shop, "mia@example.com", "manager")
    mia_id = market.me(mia)["id"]
    assert market.post(shop["url"] + "/hand-over", mia, user_id=mia_id).status_code == 403
    team = ok(market.post(shop["url"] + "/hand-over", shop["owner"], user_id=mia_id))
    assert {p["email"]: p["role"] for p in team} == {"owner1@example.com": "manager", "mia@example.com": "owner"}
    assert "You are now the owner" in ok(market.get("/notifications", mia))["items"][0]["text"]


def test_diary_and_closing(market):
    shop, bea = market.shop(), market.buyer()
    order = market.buy(bea, (market.product(shop)[0], 1))
    assert market.post(shop["url"] + "/close", shop["owner"]).status_code == 409
    market.deliver(bea, shop, order["parts"][0])
    assert ok(market.post(shop["url"] + "/close", shop["owner"]))["status"] == "closed"
    assert market.get(shop["url"]).status_code == 404
    diary = ok(market.get(shop["url"] + "/diary", shop["owner"]))["items"]
    assert diary[0]["action"] == "closed the shop" and diary[-1]["action"] == "opened the shop"


def test_admins_suspend_shops_and_set_commissions(market):
    shop, bea, admin = market.shop(), market.buyer(), market.staff("a@example.com", "admin")
    variant, product = market.product(shop)
    ok(market.post("/cart/items", bea, variant_id=variant, quantity=1))
    ok(market.patch("/admin" + shop["url"], admin, suspended=True))
    assert market.get(f"/products/{product}").status_code == 404
    assert market.checkout(bea).status_code == 409
    ok(market.patch("/admin" + shop["url"], admin, suspended=False, commission_bp=2000))
    order = market.buy(bea)
    market.deliver(bea, shop, order["parts"][0])
    assert ok(market.get(shop["url"] + "/payouts", shop["owner"]))["balance_cents"] == 800
