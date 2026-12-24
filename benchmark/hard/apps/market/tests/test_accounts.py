"""Feature tests: accounts."""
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


def test_profile_and_addresses(market):
    bea, tom = market.buyer("bea@example.com"), market.buyer("tom@example.com")
    ok(market.patch("/me", bea, name="Bea", phone="555"))
    assert market.me(bea) == {"id": 1, "email": "bea@example.com", "name": "Bea", "role": "member",
                              "phone": "555", "points": 0, "wallet_cents": 0, "shops": []}
    mine = ok(market.get("/addresses", bea))
    assert [a["city"] for a in mine] == ["Bern"]
    url = f"/addresses/{mine[0]['id']}"
    assert market.put(url, tom, **HOME).status_code == 404
    assert market.client.delete("/api" + url, headers=tom).status_code == 404
    assert ok(market.put(url, bea, **{**HOME, "country": "de"}))["country"] == "DE"
    assert market.put(url, bea, **{**HOME, "country": "Germany"}).status_code == 422
    assert market.client.delete("/api" + url, headers=bea).status_code == 204
    assert ok(market.get("/addresses", bea)) == []


def test_new_password_ends_other_logins(market):
    first = market.new_user("bea@example.com", "Old-password-1")
    second = ok(market.post("/login", email="bea@example.com", password="Old-password-1"))
    second = {"Authorization": "Bearer " + second["token"]}
    body = {"old_password": "wrong-wrong", "new_password": "New-password-1"}
    assert market.post("/me/password", first, **body).status_code == 403
    ok(market.post("/me/password", first, **{**body, "old_password": "Old-password-1"}))
    assert market.get("/me", first).status_code == 200
    assert market.get("/me", second).status_code == 401
    assert market.post("/login", email="bea@example.com", password="Old-password-1").status_code == 401


def test_everything_personal_needs_a_login(market):
    for url in ("/me", "/addresses", "/cart", "/orders", "/points", "/wallet", "/notifications",
                "/wishlist", "/gift-cards", "/invitations", "/support/cases", "/admin/overview"):
        assert market.get(url).status_code == 401, url


def test_staff_areas_are_closed(market):
    member, support, admin = market.new_user(), market.staff("s@example.com"), market.staff("a@example.com", "admin")
    assert market.get("/support/cases", member).status_code == 403
    assert market.get("/admin/overview", member).status_code == 403
    assert market.get("/admin/overview", support).status_code == 403
    assert market.get("/support/cases", support).status_code == 200
    assert market.get("/admin/overview", admin).status_code == 200


def test_notifications(market):
    shop, bea = market.shop(), market.buyer()
    market.buy(bea, (market.product(shop)[0], 1))
    news = ok(market.get("/notifications", shop["owner"]))
    assert news["unseen"] == 1 and news["items"][0]["text"] == "New order 1"
    ok(market.post("/notifications/seen", shop["owner"]))
    assert ok(market.get("/notifications", shop["owner"]))["unseen"] == 0
