"""Finds out what a file really is. Reads the structure of PNG and JPEG files, not their pixels."""
import struct
import zlib

PNG_START = b"\x89PNG\r\n\x1a\n"
JPEG_START = b"\xff\xd8\xff"
MIN_SIDE, MAX_SIDE = 100, 10_000
FRAME_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
MARKERS_WITHOUT_LENGTH = {0x01, *range(0xD0, 0xD8)}


class NotAPicture(ValueError):
    """The message is for the customer."""


def png_size(data: bytes) -> tuple[int, int]:
    """Walk through all chunks, from the header to the end mark at the very end of the file."""
    place, size, has_pixels = len(PNG_START), None, False
    while place + 12 <= len(data):
        length, kind = struct.unpack(">I4s", data[place : place + 8])
        end = place + 12 + length
        if end > len(data):
            break
        content = data[place + 8 : end - 4]
        if zlib.crc32(kind + content) != struct.unpack(">I", data[end - 4 : end])[0]:
            break
        if size is None:
            if kind != b"IHDR" or length != 13:
                break
            size = struct.unpack(">II", content[:8])
        has_pixels = has_pixels or kind == b"IDAT"
        if kind == b"IEND":
            if has_pixels and end == len(data):
                return size
            break
        place = end
    raise NotAPicture("This PNG file is damaged")


def jpeg_size(data: bytes) -> tuple[int, int]:
    """Walk through the segments up to the pixels. The frame segment has the size."""
    place, size = 2, None
    while place + 4 <= len(data) and data[place] == 0xFF:
        marker = data[place + 1]
        if marker == 0xFF:  # padding
            place += 1
            continue
        if marker in MARKERS_WITHOUT_LENGTH:
            place += 2
            continue
        length = struct.unpack(">H", data[place + 2 : place + 4])[0]
        if length < 2:
            break
        if marker in FRAME_MARKERS and length >= 8 and place + 9 <= len(data):
            height, width = struct.unpack(">HH", data[place + 5 : place + 9])
            size = (width, height)
        if marker == 0xDA:
            if size and data.endswith(b"\xff\xd9"):
                return size
            break
        place += 2 + length
    raise NotAPicture("This JPEG file is damaged")


def inspect(data: bytes) -> tuple[str, int, int]:
    """The kind, width and height of a picture."""
    if data.startswith(PNG_START):
        kind, (width, height) = "png", png_size(data)
    elif data.startswith(JPEG_START):
        kind, (width, height) = "jpeg", jpeg_size(data)
    else:
        raise NotAPicture("Please choose a PNG or JPEG picture")
    if not all(MIN_SIDE <= side <= MAX_SIDE for side in (width, height)):
        raise NotAPicture(f"Each side must have {MIN_SIDE} to {MAX_SIDE} pixels")
    return kind, width, height
