"""The daily takings count declined card payments as money that came in.

The staff see wrong takings. `takings` in app/receipts.py sums all rows of `payments`
without keeping only the approved ones.
"""
import struct
import zlib
from datetime import datetime, timezone

from app.staff import set_role


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_a_declined_card_brings_in_nothing(client, new_user, db_path):
    customer = new_user("ana@example.com")
    staff = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    picture = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if picture.status_code != 201:
        raise RuntimeError("upload failed")
    line = {"picture_id": picture.json()["id"], "size": "4x6", "paper": "matte", "copies": 1}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError("order failed")
    card = {"number": "4000000000000002", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    before = datetime.now(timezone.utc)
    declined = client.post(
        f"/api/orders/{order.json()['id']}/pay",
        headers=customer,
        json={"total_cents": order.json()["total_cents"], "card": card},
    )
    after = datetime.now(timezone.utc)
    if declined.status_code != 402:
        raise RuntimeError("the card was not declined")

    days = {str(moment.date()) for moment in (before, after)}
    answers = [client.get("/api/takings", headers=staff, params={"day": day}) for day in days]
    if any(answer.status_code != 200 for answer in answers):
        raise RuntimeError("takings failed")

    assert sum(answer.json()["came_in_cents"] for answer in answers) == 0
