"""Prices, discount codes, orders, payments and refunds."""
import struct
import zlib
from datetime import datetime, timedelta, timezone

import pytest

from app.staff import set_role

ADDRESS = "1 Main Street, Springfield"
GOOD_CARD = {"number": "4242 4242 4242 4242", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
BAD_CARD = {**GOOD_CARD, "number": "4000 0000 0000 0002"}


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


@pytest.fixture
def customer(client, new_user):
    return new_user("ana@example.com")


@pytest.fixture
def staff(client, new_user, db_path):
    headers = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    return headers


def line(client, headers, copies=10, size="4x6", paper="matte"):
    sent = client.post("/api/pictures", headers=headers, files={"file": ("a.png", png(), "image/png")})
    return {"picture_id": sent.json()["id"], "size": size, "paper": paper, "copies": copies}


def place(client, headers, lines, code=""):
    return client.post("/api/orders", headers=headers, json={"lines": lines, "address": ADDRESS, "code": code})


def pay(client, headers, order, card=GOOD_CARD, key=None, **more):
    body = {"total_cents": order["total_cents"], **({"card": card} if card else {}), **more}
    extra = {"Idempotency-Key": key} if key else {}
    return client.post(f"/api/orders/{order['id']}/pay", headers={**headers, **extra}, json=body)


def test_prices(client, customer):
    order = place(client, customer, [line(client, customer, 10)]).json()
    assert (order["prints_cents"], order["shipping_cents"], order["total_cents"]) == (450, 490, 940)
    many = place(client, customer, [line(client, customer, 100, "8x10", "glossy")]).json()
    assert (many["prints_cents"], many["shipping_cents"], many["total_cents"]) == (24800, 0, 24800)


def test_a_picture_needs_enough_pixels(client, customer):
    assert place(client, customer, [line(client, customer, 1, "12x18")]).status_code == 409


def test_discount_code(client, customer, staff):
    ends_at = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    new = {"code": "spring", "kind": "percent", "value": 10, "minimum_cents": 400, "ends_at": ends_at}
    assert client.post("/api/codes", headers=customer, json=new).status_code == 403
    assert client.post("/api/codes", headers=staff, json=new).status_code == 201
    lines = [line(client, customer, 10)]
    order = place(client, customer, lines, "SPRING").json()
    assert (order["discount_cents"], order["total_cents"]) == (45, 895)
    assert place(client, customer, lines, "SPRING").status_code == 409
    assert place(client, customer, lines, "WINTER").status_code == 409
    basket = {"lines": lines, "code": "SPRING", "order_id": order["id"]}
    assert client.post("/api/quote", headers=customer, json=basket).json()["discount_cents"] == 45


def test_change_and_cancel_before_paying(client, customer):
    one = line(client, customer, 10)
    order = place(client, customer, [one]).json()
    body = {"lines": [{**one, "copies": 20}], "address": ADDRESS}
    changed = client.put(f"/api/orders/{order['id']}", headers=customer, json=body).json()
    assert changed["total_cents"] == 20 * 45 + 490
    cancelled = client.post(f"/api/orders/{order['id']}/cancel", headers=customer)
    assert cancelled.json()["status"] == "cancelled"


def test_pay_print_and_send(client, customer, staff):
    order = place(client, customer, [line(client, customer)]).json()
    paid = pay(client, customer, order)
    assert paid.status_code == 201
    assert paid.json()["card"] == "Visa ending in 4242"
    path = f"/api/orders/{order['id']}"
    assert client.post(path + "/print", headers=customer).status_code == 403
    assert [o["id"] for o in client.get("/api/queue", headers=staff).json()] == [order["id"]]
    picture = order["lines"][0]["picture_id"]
    assert client.get(f"/api/pictures/{picture}/file", headers=staff).status_code == 200
    assert client.post(path + "/print", headers=staff).json()["status"] == "printing"
    assert client.post(path + "/send", headers=staff).json()["status"] == "sent"
    receipt = client.get(path + "/receipt", headers=customer).json()
    assert (receipt["paid_cents"], receipt["kept_cents"]) == (940, 940)


def test_declined_card_and_second_try(client, customer):
    order = place(client, customer, [line(client, customer)]).json()
    assert pay(client, customer, order, BAD_CARD).status_code == 402
    assert client.get(f"/api/orders/{order['id']}", headers=customer).json()["status"] == "unpaid"
    assert pay(client, customer, order).status_code == 201
    history = client.get(f"/api/orders/{order['id']}/payments", headers=customer).json()
    assert [p["status"] for p in history] == ["declined", "approved"]


def test_impossible_cards_are_refused(client, customer):
    order = place(client, customer, [line(client, customer)]).json()
    assert pay(client, customer, order, {**GOOD_CARD, "number": "4242 4242 4242 4241"}).status_code == 422
    assert pay(client, customer, order, {**GOOD_CARD, "expiry_year": 2020}).status_code == 422


def test_the_customer_pays_what_they_saw(client, customer):
    order = place(client, customer, [line(client, customer)]).json()
    assert pay(client, customer, {**order, "total_cents": 1}).status_code == 409


def test_repeated_payment(client, customer):
    order = place(client, customer, [line(client, customer)]).json()
    first, second = (pay(client, customer, order, key="abc") for _ in range(2))
    assert (first.status_code, first.json()) == (second.status_code, second.json())
    assert len(client.get(f"/api/orders/{order['id']}/payments", headers=customer).json()) == 1


def test_saved_card(client, customer):
    order = place(client, customer, [line(client, customer)]).json()
    assert pay(client, customer, order, save_card=True).status_code == 201
    card = client.get("/api/cards", headers=customer).json()[0]
    assert (card["brand"], card["last4"]) == ("Visa", "4242")
    second = place(client, customer, [line(client, customer)]).json()
    assert pay(client, customer, second, None, saved_card_id=card["id"]).status_code == 201
    assert client.delete(f"/api/cards/{card['id']}", headers=customer).status_code == 204
    assert client.get("/api/cards", headers=customer).json() == []


def test_cancelling_a_paid_order_pays_back(client, customer):
    order = place(client, customer, [line(client, customer)]).json()
    pay(client, customer, order)
    cancelled = client.post(f"/api/orders/{order['id']}/cancel", headers=customer).json()
    assert (cancelled["status"], cancelled["paid_back_cents"]) == ("cancelled", 940)


def test_staff_pay_back_a_part(client, customer, staff):
    order = place(client, customer, [line(client, customer)]).json()
    pay(client, customer, order)
    path = f"/api/orders/{order['id']}"
    client.post(path + "/print", headers=staff)
    client.post(path + "/send", headers=staff)
    body = {"amount_cents": 300, "reason": "Two prints were damaged"}
    assert client.post(path + "/refunds", headers=customer, json=body).status_code == 403
    assert client.post(path + "/refunds", headers=staff, json=body).status_code == 201
    assert client.get(path + "/receipt", headers=customer).json()["kept_cents"] == 640
    too_much = client.post(path + "/refunds", headers=staff, json={**body, "amount_cents": 5000})
    assert too_much.status_code == 409


def test_takings(client, customer, staff):
    before = datetime.now(timezone.utc)
    pay(client, customer, place(client, customer, [line(client, customer)]).json())
    after = datetime.now(timezone.utc)
    days = {str(moment.date()) for moment in (before, after)}  # the test may run at midnight
    takings = [client.get("/api/takings", headers=staff, params={"day": day}).json() for day in days]
    assert sum(t["came_in_cents"] for t in takings) == 940
    assert client.get("/api/takings", headers=customer, params={"day": days.pop()}).status_code == 403
