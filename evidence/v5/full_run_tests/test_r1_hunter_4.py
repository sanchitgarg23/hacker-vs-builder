"""The daily takings count declined payments as money that came in.

The staff see wrong takings and a wrong difference. app/receipts.py `takings` sums every row of
`payments` of that day without `status = 'approved'`.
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
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError(sent.text)
    line = {"picture_id": sent.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError(order.text)
    card = {"number": "4000000000000002", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    before = datetime.now(timezone.utc)
    declined = client.post(
        f"/api/orders/{order.json()['id']}/pay",
        headers=customer,
        json={"total_cents": order.json()["total_cents"], "card": card},
    )
    after = datetime.now(timezone.utc)
    if declined.status_code != 402:
        raise RuntimeError(declined.text)
    came_in = 0
    for day in {str(before.date()), str(after.date())}:
        takings = client.get("/api/takings", headers=staff, params={"day": day})
        if takings.status_code != 200:
            raise RuntimeError(takings.text)
        came_in += takings.json()["came_in_cents"]

    assert came_in == 0
