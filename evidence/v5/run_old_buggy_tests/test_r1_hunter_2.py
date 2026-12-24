"""Deleting a picture of an open order is refused but still destroys the picture file.

The customer loses the picture and the staff cannot print the order. `delete` in
app/pictures.py removes the file before it checks whether an open order needs it.
"""
import struct
import zlib


def png(width=1200, height=1800):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_a_refused_delete_keeps_the_file(client, new_user):
    customer = new_user("ana@example.com")
    data = png()
    picture = client.post("/api/pictures", headers=customer, files={"file": ("a.png", data, "image/png")})
    if picture.status_code != 201:
        raise RuntimeError("upload failed")
    picture_id = picture.json()["id"]
    line = {"picture_id": picture_id, "size": "4x6", "paper": "matte", "copies": 1}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError("order failed")

    client.delete(f"/api/pictures/{picture_id}", headers=customer)

    shown = client.get(f"/api/pictures/{picture_id}/file", headers=customer)
    assert shown.status_code == 200
    assert shown.content == data
