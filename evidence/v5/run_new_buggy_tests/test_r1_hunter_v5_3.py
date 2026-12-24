"""A refused delete still destroys the picture file of an open order.

The customer loses the picture and the staff cannot print an order that may already be paid. `delete`
in app/pictures.py calls `files.delete` before it checks whether an open order needs the picture.
"""
import struct
import zlib


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 100))
            + chunk(b"IEND", b""))


def test_picture_survives_a_refused_delete(client, new_user):
    customer = new_user()
    data = png()
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", data, "image/png")})
    if sent.status_code != 201:
        raise RuntimeError("upload failed")
    picture = sent.json()["id"]
    line = {"picture_id": picture, "size": "4x6", "paper": "matte", "copies": 1}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError("order failed")
    refused = client.delete(f"/api/pictures/{picture}", headers=customer)
    if refused.status_code < 400:
        raise RuntimeError("the delete was not refused")

    shown = client.get(f"/api/pictures/{picture}/file", headers=customer)
    assert shown.status_code == 200
    assert shown.content == data
