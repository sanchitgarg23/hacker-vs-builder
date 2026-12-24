"""Feature tests: catalog."""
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


def test_search_and_product_details(market):
    shop, other = market.shop(), market.shop()
    lamp = market.product(shop, 3000, title="Blue Lamp", category="home", description="Bright")[1]
    book = market.product(other, 1200, title="Über Lampen", category="books")[1]
    draft = ok(market.post(shop["url"] + "/products", shop["owner"], title="Secret lamp"))["id"]
    find = lambda **q: [p["id"] for p in ok(market.get("/products", params=q))["items"]]
    assert find() == [book, lamp]
    assert find(q="lamp") == [book, lamp] and find(q="ÜBER") == [book] and find(q="bright") == [lamp]
    assert find(category="home") == [lamp] and find(shop_id=other["id"]) == [book]
    assert find(sort="cheapest") == [book, lamp] and find(sort="dearest") == [lamp, book]
    assert find(max_cents=2000) == [book] and find(min_cents=2000) == [lamp] and find(q="%") == []
    assert market.get("/products", params={"sort": "price"}).status_code == 422
    assert market.get(f"/products/{draft}").status_code == 404
    shown = ok(market.get(f"/products/{lamp}"))
    assert shown["from_cents"] == 3000 and shown["variants"][0]["available"] == 10


def test_products_and_variants(market):
    shop, other = market.shop(), market.shop()
    made = ok(market.post(shop["url"] + "/products", shop["owner"], title="Cup"))
    url = f"{shop['url']}/products/{made['id']}"
    assert market.patch(url, shop["owner"], status="active").status_code == 409
    body = {"name": "Red", "sku": "CUP-R", "price_cents": 500}
    red = ok(market.post(url + "/variants", shop["owner"], **body))["variants"][0]["id"]
    assert market.post(url + "/variants", shop["owner"], **body).status_code == 409
    assert market.post(url + "/variants", shop["owner"], **{**body, "sku": "X", "price_cents": 0}).status_code == 422
    assert market.get(f"{other['url']}/products/{made['id']}", other["owner"]).status_code == 404
    assert market.patch(f"{other['url']}/variants/{red}", other["owner"], price_cents=1).status_code == 404
    ok(market.patch(url, shop["owner"], status="active", title="Mug"))
    assert ok(market.get(f"/products/{made['id']}"))["title"] == "Mug"
    ok(market.patch(url, shop["owner"], status="archived"))
    assert market.get(f"/products/{made['id']}").status_code == 404


def test_shared_page_shows_markup_and_no_scripts(market):
    text = "**Strong** and *nice*\n\n- one\n- two\n\n<script>alert(1)</script>"
    product = market.product(market.shop(), title="<b>Lamp</b>", description=text)[1]
    page = market.client.get(f"/p/{product}").text
    assert "<strong>Strong</strong> and <em>nice</em>" in page and "<li>one</li><li>two</li>" in page
    assert "<script>" not in page and "<b>Lamp</b>" not in page


def test_import(market):
    shop = market.shop()
    head = "sku,title,description,category,variant,price_cents,grams\n"
    rows = 'A1,Shirt,"Soft, **warm**",clothes,S,1500,200\nA2,Shirt,"Soft, **warm**",clothes,M,1600,210\n'
    url = shop["url"] + "/import"
    assert ok(market.post(url, shop["owner"], csv=head + rows)) == {"added": 2, "changed": 0}
    items = ok(market.get(shop["url"] + "/products", shop["owner"]))["items"]
    assert [v["price_cents"] for v in items[0]["variants"]] == [1500, 1600] and len(items) == 1
    changed = head + "A1,Shirt,<i>New</i>,clothes,S,1400,200\n"
    assert ok(market.post(url, shop["owner"], csv=changed)) == {"added": 0, "changed": 1}
    ok(market.patch(f"{shop['url']}/products/{items[0]['id']}", shop["owner"], status="active"))
    assert "&lt;i&gt;New&lt;/i&gt;" in market.client.get(f"/p/{items[0]['id']}").text
    for bad in ("nope\n", head + "A3,Hat,,hats,One,100,1\n", head + "A3,Hat,,clothes,One,0,1\n",
                head + "A4,Hat,,clothes,One,100,1\nA4,Hat,,clothes,Two,100,1\n", head + "A5,Hat\n"):
        assert market.post(url, shop["owner"], csv=bad).status_code == 422, bad
    assert len(ok(market.get(shop["url"] + "/products", shop["owner"]))["items"]) == 1


def test_reviews_and_questions(market):
    shop, bea = market.shop(), market.buyer()
    variant, product = market.product(shop)
    url = f"/products/{product}"
    assert market.post(url + "/reviews", bea, stars=5).status_code == 403
    order = market.buy(bea, (variant, 1))
    market.deliver(bea, shop, order["parts"][0])
    review = ok(market.post(url + "/reviews", bea, stars=4, text="Good"))
    assert market.post(url + "/reviews", bea, stars=1).status_code == 409
    assert market.post(url + "/reviews", shop["owner"], stars=5).status_code == 403
    assert market.put(f"/reviews/{review['id']}/answer", bea, text="Hi").status_code == 403
    ok(market.put(f"/reviews/{review['id']}/answer", shop["owner"], text="Thanks"))
    assert ok(market.get(url + "/reviews"))["items"][0]["answer"] == "Thanks"
    assert ok(market.get(url))["stars"] == 4.0
    question = ok(market.post(url + "/questions", bea, text="How big?"))
    assert market.put(f"/questions/{question['id']}/answer", bea, text="Big").status_code == 403
    ok(market.put(f"/questions/{question['id']}/answer", shop["owner"], text="Small"))
    assert ok(market.get(url + "/questions"))["items"][0]["answer"] == "Small"


def test_wishlist_tells_about_lower_prices(market):
    shop, bea = market.shop(), market.buyer()
    variant, product = market.product(shop)
    assert market.put(f"/wishlist/{variant}", bea).status_code == 204
    ok(market.patch(f"{shop['url']}/variants/{variant}", shop["owner"], price_cents=1100))
    assert ok(market.get("/notifications", bea))["items"] == []
    ok(market.patch(f"{shop['url']}/variants/{variant}", shop["owner"], price_cents=700))
    assert ok(market.get("/notifications", bea))["items"][0]["text"] == "Lamp now costs 7.00"
    assert ok(market.get("/wishlist", bea))[0]["price_cents"] == 700
    assert market.client.delete(f"/api/wishlist/{variant}", headers=bea).status_code == 204
    assert ok(market.get("/wishlist", bea)) == []
