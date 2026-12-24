"""A picture is accepted when only one of its sides is within 100 to 10,000 pixels.

The shop stores impossible pictures, which can then be ordered. `inspect` in app/images.py
uses `any` where both sides must be in range.
"""
import struct
import zlib


def png(width, height):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_both_sides_must_be_in_range(client, new_user):
    customer = new_user("ana@example.com")
    for width, height in ((500, 20_000), (10, 500)):
        sent = client.post(
            "/api/pictures", headers=customer, files={"file": ("a.png", png(width, height), "image/png")}
        )
        assert sent.status_code in (400, 409, 413, 415, 422)
