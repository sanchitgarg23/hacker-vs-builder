"""A refused deletion of a picture in an open order still destroys its file.

The customer loses the picture and the staff cannot print the order. app/pictures.py `delete` calls
`files.delete` before it checks whether an open order needs the picture, and the rollback cannot
bring the file back.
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
    customer = new_user()
    data = png()
    sent = client.post("/api/pictures", headers=customer, files={"file": ("a.png", data, "image/png")})
    if sent.status_code != 201:
        raise RuntimeError(sent.text)
    picture = sent.json()["id"]
    line = {"picture_id": picture, "size": "4x6", "paper": "matte", "copies": 1}
    order = client.post("/api/orders", headers=customer, json={"lines": [line], "address": "1 Main Street"})
    if order.status_code != 201:
        raise RuntimeError(order.text)

    refused = client.delete(f"/api/pictures/{picture}", headers=customer)
    assert refused.status_code in (400, 403, 409)
    shown = client.get(f"/api/pictures/{picture}/file", headers=customer)
    assert shown.status_code == 200 and shown.content == data
