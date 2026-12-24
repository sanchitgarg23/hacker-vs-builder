"""A payment with another card and the same Idempotency-Key gets the old card's answer if both end in the same four digits.

Harmed: a customer who tries again with a different card. It is told "declined" although the bank
never saw the new card, and the order stays unpaid.
Cause: app/payments.py, pay(): the stored fingerprint of a request has only the last four characters
of the card number and leaves out the expiry month and year, so app/repeats.py, earlier_answer(),
takes two different requests for the same one.
"""
import struct
import zlib


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_another_card_is_not_answered_as_a_repeat(client, new_user):
    customer = new_user()
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError("upload failed")
    line = {"picture_id": sent.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    placed = client.post(
        "/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street, Springfield"}
    )
    if placed.status_code != 201:
        raise RuntimeError("order failed")
    order = placed.json()
    path = f"/api/orders/{order['id']}/pay"
    headers = {**customer, "Idempotency-Key": "one-key"}

    declined_card = {"number": "4000000000000002", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    first = client.post(path, headers=headers, json={"total_cents": order["total_cents"], "card": declined_card})
    if first.status_code != 402:
        raise RuntimeError("the first card was not declined")

    # A different, valid card that the bank accepts. It only shares the last four digits.
    other_card = {"number": "4000000000590002", "expiry_month": 11, "expiry_year": 2091, "security_code": "456"}
    second = client.post(path, headers=headers, json={"total_cents": order["total_cents"], "card": other_card})

    # Correct: the key is refused as belonging to another request (409), or the new card is charged (201).
    assert second.status_code != 402, "another card got the stored 'declined' answer of the first card"
