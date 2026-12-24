"""A declined payment is not money that came in."""
import struct
import zlib

from app.staff import set_role

CARD = {"number": "4242424242424242", "expiry_month": 12, "expiry_year": 2090, "security_code": "739"}


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0")) + chunk(b"IEND", b"")


def ok(response):
    if response.status_code >= 300:
        raise RuntimeError(f"{response.request.url} returned {response.status_code}: {response.text[:200]}")
    return response.json()


def upload(client, headers, data=None):
    return client.post("/api/pictures", headers=headers, files={"file": ("a.png", data or png(), "image/png")})


def order(client, headers):
    line = {"picture_id": ok(upload(client, headers))["id"], "size": "4x6", "paper": "matte", "copies": 10}
    return ok(client.post("/api/orders", headers=headers, json={"lines": [line], "address": "1 Main Street"}))


def pay(client, headers, made, card=CARD, **more):
    body = {"total_cents": made["total_cents"], "card": card}
    return client.post(f"/api/orders/{made['id']}/pay", headers={**headers, **more}, json=body)


def staff(new_user, db_path):
    headers = new_user("sam@example.com")
    set_role(db_path, "sam@example.com", "staff")
    return headers


def test_takings_leave_out_declined_payments(client, new_user, db_path):
    from datetime import datetime, timezone

    headers, worker = new_user(), staff(new_user, db_path)
    days = {str(datetime.now(timezone.utc).date())}
    made = order(client, headers)
    if pay(client, headers, made, {**CARD, "number": "4000000000000002"}).status_code != 402:
        raise RuntimeError("the card was not declined")
    days.add(str(datetime.now(timezone.utc).date()))  # the test may run at midnight
    takings = [ok(client.get("/api/takings", headers=worker, params={"day": day})) for day in days]
    assert sum(t["came_in_cents"] for t in takings) == 0
