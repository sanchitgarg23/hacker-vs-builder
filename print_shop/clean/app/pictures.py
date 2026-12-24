"""Uploading, showing, sharing and deleting pictures."""
from fastapi import APIRouter, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import clock, images, security
from .accounts import User
from .db import Db
from .fields import Id, text
from .permissions import is_staff
from .storage import Files

MAX_BYTES = 5 * 1024 * 1024
MAX_PICTURES = 50
SHARE_DAYS = 7
NAME_LENGTH = 120
TYPES = {"png": "image/png", "jpeg": "image/jpeg"}
# Browsers must show a picture as a picture, whatever else the file may contain.
SAFE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cache-Control": "private, no-store",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS pictures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    bytes INTEGER NOT NULL,
    stored_as TEXT NOT NULL UNIQUE,
    share_hash TEXT UNIQUE,
    share_ends_at INTEGER,
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Rename(BaseModel):
    name: text(1, NAME_LENGTH)


def clean_name(name: str | None) -> str:
    """A name without characters that cannot be shown."""
    shown = "".join(c for c in name or "" if c.isprintable()).strip()
    return shown[:NAME_LENGTH].strip() or "picture"


def upload_name(path: str | None) -> str:
    """The name for an uploaded file: only the last part, because some browsers send a whole path."""
    return clean_name((path or "").replace("\\", "/").split("/")[-1])


def picture_json(picture) -> dict:
    shared = picture["share_hash"] is not None and picture["share_ends_at"] > clock.now()
    return {
        "id": picture["id"],
        "name": picture["name"],
        "kind": picture["kind"],
        "width": picture["width"],
        "height": picture["height"],
        "bytes": picture["bytes"],
        "shared_until": clock.iso(picture["share_ends_at"]) if shared else None,
        "created_at": clock.iso(picture["created_at"]),
    }


def find_own(con, picture_id: int, user: dict):
    picture = con.execute(
        "SELECT * FROM pictures WHERE id = ? AND user_id = ?", (picture_id, user["id"])
    ).fetchone()
    if picture is None:
        raise HTTPException(404, "Picture not found")
    return picture


def find_visible(con, picture_id: int, user: dict):
    """The owner sees a picture, and staff see it when it belongs to a paid order."""
    if is_staff(user):
        picture = con.execute(
            "SELECT * FROM pictures WHERE id = ? AND EXISTS ("
            "SELECT 1 FROM order_lines JOIN orders ON orders.id = order_lines.order_id "
            "WHERE picture_id = pictures.id AND orders.status IN ('paid', 'printing', 'sent'))",
            (picture_id,),
        ).fetchone()
        if picture is not None:
            return picture
    return find_own(con, picture_id, user)


def find_shared(con, token: str):
    picture = con.execute(
        "SELECT * FROM pictures WHERE share_hash = ? AND share_ends_at > ?",
        (security.hash_token(token), clock.now()),
    ).fetchone()
    if picture is None:
        raise HTTPException(404, "This link does not work any more")
    return picture


def send_file(files, picture) -> FileResponse:
    return FileResponse(
        files.path(picture["stored_as"]),
        media_type=TYPES[picture["kind"]],
        # A browser that saves the file would drop everything before a slash.
        filename=picture["name"].replace("/", "-").replace("\\", "-"),
        content_disposition_type="inline",
        headers=SAFE_HEADERS,
    )


@router.post("/pictures", status_code=201)
def upload(file: UploadFile, db: Db, files: Files, user: User):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "A picture can have at most 5 MB")
    try:
        kind, width, height = images.inspect(data)
    except images.NotAPicture as problem:
        raise HTTPException(415, str(problem))
    stored_as = files.save(data)
    try:
        with db.write() as con:
            count = con.execute(
                "SELECT COUNT(*) FROM pictures WHERE user_id = ?", (user["id"],)
            ).fetchone()[0]
            if count >= MAX_PICTURES:
                raise HTTPException(409, f"You can keep {MAX_PICTURES} pictures. Delete one first.")
            picture_id = con.execute(
                "INSERT INTO pictures (user_id, name, kind, width, height, bytes, stored_as, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (user["id"], upload_name(file.filename), kind, width, height, len(data), stored_as, clock.now()),
            ).lastrowid
            return picture_json(find_own(con, picture_id, user))
    except BaseException:
        files.delete(stored_as)
        raise


@router.get("/pictures")
def my_pictures(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT * FROM pictures WHERE user_id = ? ORDER BY id DESC", (user["id"],)
        ).fetchall()
    return [picture_json(row) for row in rows]


@router.get("/pictures/{picture_id}")
def one_picture(picture_id: Id, db: Db, user: User):
    with db.read() as con:
        return picture_json(find_own(con, picture_id, user))


@router.get("/pictures/{picture_id}/file")
def picture_file(picture_id: Id, db: Db, files: Files, user: User):
    with db.read() as con:
        return send_file(files, find_visible(con, picture_id, user))


@router.patch("/pictures/{picture_id}")
def rename(picture_id: Id, body: Rename, db: Db, user: User):
    with db.write() as con:
        find_own(con, picture_id, user)
        con.execute("UPDATE pictures SET name = ? WHERE id = ?", (clean_name(body.name), picture_id))
        return picture_json(find_own(con, picture_id, user))


@router.delete("/pictures/{picture_id}", status_code=204)
def delete(picture_id: Id, db: Db, files: Files, user: User):
    with db.write() as con:
        picture = find_own(con, picture_id, user)
        needed = con.execute(
            "SELECT 1 FROM order_lines JOIN orders ON orders.id = order_lines.order_id "
            "WHERE picture_id = ? AND orders.status IN ('unpaid', 'paid', 'printing')",
            (picture_id,),
        ).fetchone()
        if needed:
            raise HTTPException(409, "This picture is part of an open order")
        con.execute("UPDATE order_lines SET picture_id = NULL WHERE picture_id = ?", (picture_id,))
        con.execute("DELETE FROM pictures WHERE id = ?", (picture_id,))
    files.delete(picture["stored_as"])
    return Response(status_code=204)


@router.post("/pictures/{picture_id}/share", status_code=201)
def share(picture_id: Id, db: Db, user: User):
    token, ends_at = security.new_token(), clock.now() + SHARE_DAYS * clock.DAY
    with db.write() as con:
        find_own(con, picture_id, user)
        con.execute(
            "UPDATE pictures SET share_hash = ?, share_ends_at = ? WHERE id = ?",
            (security.hash_token(token), ends_at, picture_id),
        )
    return {"token": token, "ends_at": clock.iso(ends_at)}


@router.delete("/pictures/{picture_id}/share", status_code=204)
def stop_sharing(picture_id: Id, db: Db, user: User):
    with db.write() as con:
        find_own(con, picture_id, user)
        con.execute(
            "UPDATE pictures SET share_hash = NULL, share_ends_at = NULL WHERE id = ?", (picture_id,)
        )
    return Response(status_code=204)


@router.get("/shared/{token}")
def shared_picture(token: str, db: Db):
    with db.read() as con:
        picture = find_shared(con, token)
    return {key: picture[key] for key in ("name", "width", "height")}


@router.get("/shared/{token}/file")
def shared_file(token: str, db: Db, files: Files):
    with db.read() as con:
        return send_file(files, find_shared(con, token))
