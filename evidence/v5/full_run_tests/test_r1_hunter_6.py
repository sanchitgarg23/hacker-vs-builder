"""A picture is accepted when only one of its sides is within 100 to 10,000 pixels.

Customers and the shop get impossible pictures stored, such as 50 x 1000 or 1000 x 20000 pixels.
app/images.py `inspect` uses `any(...)` over the two sides where it needs `all(...)`.
"""
import struct
import zlib


def png(width, height):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_both_sides_must_be_within_the_limits(client, new_user):
    customer = new_user()
    statuses = [
        client.post(
            "/api/pictures", headers=customer, files={"file": ("a.png", png(*sides), "image/png")}
        ).status_code
        for sides in ((50, 1000), (1000, 20000))
    ]
    assert all(status in (400, 413, 415, 422) for status in statuses), statuses
