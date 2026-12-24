"""A picture is accepted when only one of its sides is within 100 to 10,000 pixels.

The shop stores impossible pictures, such as 50 or 50,000 pixels on one side. `inspect` in
app/images.py uses `any` where it needs `all` for the two sides.
"""
import struct
import zlib


def png(width, height):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 100))
            + chunk(b"IEND", b""))


def test_both_sides_must_be_in_range(client, new_user):
    customer = new_user()
    good = client.post("/api/pictures", headers=customer, files={"file": ("a.png", png(1000, 1000), "image/png")})
    if good.status_code != 201:
        raise RuntimeError("a normal upload failed")

    narrow = client.post("/api/pictures", headers=customer, files={"file": ("b.png", png(50, 1000), "image/png")})
    assert narrow.status_code in (400, 409, 413, 415, 422)
