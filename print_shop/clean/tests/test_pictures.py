"""Accounts, uploading, sharing and deleting pictures."""
import struct
import zlib

from app.staff import set_role


def png(width=1200, height=1800):
    """A small file with the structure of a PNG picture of any size."""

    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * 100)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def jpeg(width=1200, height=1800):
    frame = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    return (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        + b"\xff\xc0" + struct.pack(">H", len(frame) + 2) + frame
        + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00" + b"\x12\x34" + b"\xff\xd9"
    )  # fmt: skip


def upload(client, headers, data=None, name="beach.png", kind="image/png"):
    return client.post("/api/pictures", headers=headers, files={"file": (name, data or png(), kind)})


def test_upload_and_look_at_a_picture(client, new_user):
    headers = new_user()
    sent = upload(client, headers)
    assert sent.status_code == 201
    picture = sent.json()
    assert (picture["name"], picture["kind"]) == ("beach.png", "png")
    assert (picture["width"], picture["height"]) == (1200, 1800)
    assert [p["id"] for p in client.get("/api/pictures", headers=headers).json()] == [picture["id"]]
    file = client.get(f"/api/pictures/{picture['id']}/file", headers=headers)
    assert file.status_code == 200 and file.content == png()
    assert file.headers["content-type"] == "image/png"


def test_jpeg_works_too(client, new_user):
    headers = new_user()
    picture = upload(client, headers, jpeg(640, 480), "cat.jpg", "image/jpeg").json()
    assert (picture["kind"], picture["width"], picture["height"]) == ("jpeg", 640, 480)


def test_other_files_are_refused(client, new_user):
    headers = new_user()
    assert upload(client, headers, b"just some text", "notes.txt", "text/plain").status_code == 415
    assert upload(client, headers, png(50, 50)).status_code == 415
    assert client.post("/api/pictures", files={"file": ("a.png", png(), "image/png")}).status_code == 401
    assert client.get("/api/pictures", headers=headers).json() == []


def test_too_large_is_refused(client, new_user):
    headers = new_user()
    assert upload(client, headers, png() + b"\0" * (5 * 1024 * 1024)).status_code == 413


def test_rename_and_delete(client, new_user):
    headers = new_user()
    picture = upload(client, headers).json()
    path = f"/api/pictures/{picture['id']}"
    assert client.patch(path, headers=headers, json={"name": "Holiday 24/12"}).json()["name"] == "Holiday 24/12"
    assert client.delete(path, headers=headers).status_code == 204
    assert client.get(path, headers=headers).status_code == 404


def test_pictures_are_private(client, new_user):
    picture = upload(client, new_user()).json()
    other = new_user()
    assert client.get(f"/api/pictures/{picture['id']}", headers=other).status_code == 404
    assert client.get(f"/api/pictures/{picture['id']}/file").status_code == 401


def test_share_with_a_link(client, new_user):
    headers = new_user()
    picture = upload(client, headers).json()
    token = client.post(f"/api/pictures/{picture['id']}/share", headers=headers).json()["token"]
    assert client.get(f"/api/shared/{token}").json() == {"name": "beach.png", "width": 1200, "height": 1800}
    assert client.get(f"/api/shared/{token}/file").content == png()
    assert client.get("/api/shared/something/file").status_code == 404


def test_staff_tool(client, new_user, db_path):
    headers = new_user("sam@example.com")
    assert client.get("/api/me", headers=headers).json()["role"] == "customer"
    set_role(db_path, "sam@example.com", "staff")
    assert client.get("/api/me", headers=headers).json()["role"] == "staff"
