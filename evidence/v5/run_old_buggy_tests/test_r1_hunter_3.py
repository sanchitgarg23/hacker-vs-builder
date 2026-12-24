"""The full card number and security code are stored in the database after a payment with an Idempotency-Key.

Every customer who pays through the page is harmed, because the page always sends a key.
`pay` in app/payments.py puts `body.model_dump()`, card included, into the request that
`remember` in app/repeats.py writes to the `answers` table.
"""
import sqlite3
import struct
import zlib


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_the_card_number_is_not_stored(client, new_user, db_path):
    customer = new_user("ana@example.com")
    picture = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if picture.status_code != 201:
        raise RuntimeError("upload failed")
    line = {"picture_id": picture.json()["id"], "size": "4x6", "paper": "matte", "copies": 1}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError("order failed")
    number = "4242424242424242"
    card = {"number": number, "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    paid = client.post(
        f"/api/orders/{order.json()['id']}/pay",
        headers={**customer, "Idempotency-Key": "key-1"},
        json={"total_cents": order.json()["total_cents"], "card": card},
    )
    if paid.status_code != 201:
        raise RuntimeError("payment failed")

    con = sqlite3.connect(db_path)
    try:
        stored = "\n".join(con.iterdump())
    finally:
        con.close()

    assert number not in stored
