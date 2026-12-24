"""Staff can pay back more than was paid by refunding the same order several times.

The shop loses money and its takings become wrong. `pay_back` in app/refunds.py compares only the
new amount with the payment and ignores what was already paid back (`paid_back`).
"""
import struct
import zlib

from app.staff import set_role


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 100))
            + chunk(b"IEND", b""))


def test_refunds_together_never_exceed_the_payment(client, new_user, db_path):
    customer = new_user("ana@example.com")
    staff = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError("upload failed")
    line = {"picture_id": sent.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"}).json()
    path = f"/api/orders/{order['id']}"
    card = {"number": "4242424242424242", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    paid = client.post(path + "/pay", headers=customer, json={"total_cents": order["total_cents"], "card": card})
    printed = client.post(path + "/print", headers=staff)
    shipped = client.post(path + "/send", headers=staff)
    if (paid.status_code, printed.status_code, shipped.status_code) != (201, 200, 200):
        raise RuntimeError("could not pay and send the order")
    body = {"amount_cents": 600, "reason": "Damaged prints"}
    first = client.post(path + "/refunds", headers=staff, json=body)
    if first.status_code != 201:
        raise RuntimeError("first refund failed")

    client.post(path + "/refunds", headers=staff, json=body)

    receipt = client.get(path + "/receipt", headers=customer).json()
    assert receipt["paid_back_cents"] <= receipt["paid_cents"]
