"""Several partial refunds can pay back more than the customer paid.

The shop loses money. app/refunds.py `pay_back` compares only the new amount with the payment and
ignores what has already been paid back for it.
"""
import struct
import zlib

from app.staff import set_role


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_refunds_never_exceed_the_payment(client, new_user, db_path):
    customer = new_user("ana@example.com")
    staff = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError(sent.text)
    line = {"picture_id": sent.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError(order.text)
    path = f"/api/orders/{order.json()['id']}"
    card = {"number": "4242424242424242", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    total = order.json()["total_cents"]
    steps = [
        client.post(path + "/pay", headers=customer, json={"total_cents": total, "card": card}),
        client.post(path + "/print", headers=staff),
        client.post(path + "/send", headers=staff),
    ]
    if [s.status_code for s in steps] != [201, 200, 200]:
        raise RuntimeError([s.text for s in steps])
    body = {"amount_cents": total * 2 // 3, "reason": "Damaged prints"}
    first = client.post(path + "/refunds", headers=staff, json=body)
    if first.status_code != 201:
        raise RuntimeError(first.text)

    second = client.post(path + "/refunds", headers=staff, json=body)
    assert second.status_code in (400, 403, 409, 422)
