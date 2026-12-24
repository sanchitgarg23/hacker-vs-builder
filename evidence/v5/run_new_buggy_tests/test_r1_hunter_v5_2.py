"""The full card number and security code are stored in the database when a payment has an Idempotency-Key.

Every customer who pays through the page is harmed if the database leaks. `pay` in app/payments.py puts
`body.model_dump()`, card data included, into the request that `repeats.remember` (app/repeats.py)
writes to the `answers` table.
"""
import sqlite3
import struct
import zlib


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 100))
            + chunk(b"IEND", b""))


def test_card_number_is_not_stored(client, new_user, db_path):
    customer = new_user()
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError("upload failed")
    line = {"picture_id": sent.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"}).json()
    number = "4242424242424242"
    card = {"number": number, "expiry_month": 12, "expiry_year": 2090, "security_code": "987"}
    paid = client.post(f"/api/orders/{order['id']}/pay", headers={**customer, "Idempotency-Key": "key-1"},
                       json={"total_cents": order["total_cents"], "card": card})
    if paid.status_code != 201:
        raise RuntimeError("payment failed")

    con = sqlite3.connect(str(db_path))
    try:
        stored = "\n".join(con.iterdump())
    finally:
        con.close()
    assert number not in stored
