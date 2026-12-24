"""The daily takings count declined payments as money that came in.

The staff see takings that are higher than what was really received. `takings` in app/receipts.py
sums all rows of `payments` without `status = 'approved'`.
"""
import struct
import zlib
from datetime import datetime, timezone

from app.staff import set_role


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 100))
            + chunk(b"IEND", b""))


def test_declined_payment_is_not_takings(client, new_user, db_path):
    customer = new_user("ana@example.com")
    staff = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError("upload failed")
    line = {"picture_id": sent.json()["id"], "size": "4x6", "paper": "matte", "copies": 10}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"}).json()
    card = {"number": "4000000000000002", "expiry_month": 12, "expiry_year": 2090, "security_code": "123"}
    before = datetime.now(timezone.utc)
    declined = client.post(f"/api/orders/{order['id']}/pay", headers=customer,
                           json={"total_cents": order["total_cents"], "card": card})
    after = datetime.now(timezone.utc)
    if declined.status_code != 402:
        raise RuntimeError("the card was not declined")

    days = {str(before.date()), str(after.date())}
    takings = [client.get("/api/takings", headers=staff, params={"day": day}) for day in days]
    if any(t.status_code != 200 for t in takings):
        raise RuntimeError("takings failed")
    assert sum(t.json()["came_in_cents"] for t in takings) == 0
