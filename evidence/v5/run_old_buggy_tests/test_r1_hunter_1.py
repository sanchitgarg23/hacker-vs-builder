"""Staff can pay back more than the customer paid by making several refunds.

The shop loses money. `pay_back` in app/refunds.py compares only the new amount with the
payment and ignores what was already paid back.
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


def test_refunds_together_cannot_exceed_the_payment(client, new_user, db_path):
    customer = new_user("ana@example.com")
    staff = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    picture = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if picture.status_code != 201:
        raise RuntimeError("upload failed")
    line = {"picture_id": picture.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError("order failed")
    total = order.json()["total_cents"]
    path = f"/api/orders/{order.json()['id']}"
    card = {"number": "4242424242424242", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    paid = client.post(path + "/pay", headers=customer, json={"total_cents": total, "card": card})
    printed = client.post(path + "/print", headers=staff)
    sent = client.post(path + "/send", headers=staff)
    if (paid.status_code, printed.status_code, sent.status_code) != (201, 200, 200):
        raise RuntimeError("payment or sending failed")
    body = {"amount_cents": total - 100, "reason": "Damaged prints"}
    if client.post(path + "/refunds", headers=staff, json=body).status_code != 201:
        raise RuntimeError("first refund failed")

    second = client.post(path + "/refunds", headers=staff, json=body)

    assert second.status_code in (400, 403, 409, 422)
