"""The full card number and security code are stored in the database when a payment has an Idempotency-Key.

Every customer who pays through the page is harmed, because the page always sends a key: anyone who
reads the database file gets their card. app/payments.py `pay` puts `body.model_dump()`, with the whole
card, into `request`, and app/repeats.py `remember` stores it as JSON in the `answers` table.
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
    customer = new_user()
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError(sent.text)
    line = {"picture_id": sent.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError(order.text)
    number = "4242424242424242"
    card = {"number": number, "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    paid = client.post(
        f"/api/orders/{order.json()['id']}/pay",
        headers={**customer, "Idempotency-Key": "key-1"},
        json={"total_cents": order.json()["total_cents"], "card": card},
    )
    if paid.status_code != 201:
        raise RuntimeError(paid.text)

    con = sqlite3.connect(str(db_path))
    try:
        tables = [row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        holding = [
            table
            for table in tables
            if any(number in str(value) for row in con.execute(f'SELECT * FROM "{table}"') for value in row)
        ]
    finally:
        con.close()
    assert holding == []
