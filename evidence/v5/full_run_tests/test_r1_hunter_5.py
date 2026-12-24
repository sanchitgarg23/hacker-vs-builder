"""Staff can see the picture of an order that was cancelled without ever being paid.

The customer's private picture is shown to staff, who may only see pictures of paid orders.
app/pictures.py `find_visible` allows every order with `status != 'unpaid'`, which includes
cancelled orders that were never paid.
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


def test_staff_do_not_see_pictures_of_never_paid_orders(client, new_user, db_path):
    customer = new_user("ana@example.com")
    staff = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(), "image/png")})
    if sent.status_code != 201:
        raise RuntimeError(sent.text)
    picture = sent.json()["id"]
    line = {"picture_id": picture, "size": "4x6", "paper": "matte", "copies": 1}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError(order.text)
    cancelled = client.post(f"/api/orders/{order.json()['id']}/cancel", headers=customer)
    if cancelled.status_code != 200:
        raise RuntimeError(cancelled.text)

    seen = client.get(f"/api/pictures/{picture}/file", headers=staff)
    assert seen.status_code in (403, 404)
