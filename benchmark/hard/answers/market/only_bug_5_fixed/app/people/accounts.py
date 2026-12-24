"""Signup, login, logout and finding out who sends a request."""
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel

from . import security
from ..core import clock
from ..core.db import Db
from ..core.fields import Email, Password, text

SESSION_DAYS = 30
NO_USER_SALT = b"\0" * 16

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    salt BLOB NOT NULL,
    password_hash BLOB NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Signup(BaseModel):
    email: Email
    password: Password
    name: text(1, 80) = "New user"


class Login(BaseModel):
    email: Email
    password: Password


class NewPassword(BaseModel):
    old_password: Password
    new_password: Password


def bearer_token(authorization: str = Header(default="")) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "Please log in")
    return token.strip()


Token = Annotated[str, Depends(bearer_token)]


def current_user(db: Db, token: Token) -> dict:
    with db.read() as con:
        row = con.execute(
            "SELECT users.id, users.email, users.name, users.role FROM sessions "
            "JOIN users ON users.id = sessions.user_id "
            "WHERE token_hash = ? AND expires_at > ?",
            (security.hash_token(token), clock.now()),
        ).fetchone()
    if row is None:
        raise HTTPException(401, "Please log in")
    return dict(row)


User = Annotated[dict, Depends(current_user)]


def start_session(con: sqlite3.Connection, user_id: int) -> str:
    token = security.new_token()
    con.execute("DELETE FROM sessions WHERE expires_at <= ?", (clock.now(),))
    con.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
        (security.hash_token(token), user_id, clock.now() + SESSION_DAYS * clock.DAY),
    )
    return token


@router.post("/signup", status_code=201)
def signup(body: Signup, db: Db):
    salt = security.new_salt()
    password_hash = security.hash_password(body.password, salt)
    with db.write() as con:
        try:
            user_id = con.execute(
                "INSERT INTO users (email, name, salt, password_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (body.email, body.name, salt, password_hash, clock.now()),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This email already has an account")
        return {"token": start_session(con, user_id)}


@router.post("/login")
def login(body: Login, db: Db):
    with db.read() as con:
        user = con.execute(
            "SELECT id, salt, password_hash FROM users WHERE email = ?", (body.email,)
        ).fetchone()
    salt = user["salt"] if user else NO_USER_SALT
    expected = user["password_hash"] if user else b""
    if not security.same_password(body.password, salt, expected):
        raise HTTPException(401, "Wrong email or password")
    with db.write() as con:
        return {"token": start_session(con, user["id"])}


@router.post("/logout", status_code=204)
def logout(db: Db, token: Token, user: User):
    with db.write() as con:
        con.execute(
            "DELETE FROM sessions WHERE token_hash = ?", (security.hash_token(token),)
        )
    return Response(status_code=204)


@router.post("/me/password", status_code=204)
def change_password(body: NewPassword, db: Db, token: Token, user: User):
    """All other logins of this account end."""
    with db.read() as con:
        row = con.execute(
            "SELECT salt, password_hash FROM users WHERE id = ?", (user["id"],)
        ).fetchone()
    if not security.same_password(body.old_password, row["salt"], row["password_hash"]):
        raise HTTPException(403, "The old password is wrong")
    salt = security.new_salt()
    password_hash = security.hash_password(body.new_password, salt)
    with db.write() as con:
        con.execute(
            "UPDATE users SET salt = ?, password_hash = ? WHERE id = ?",
            (salt, password_hash, user["id"]),
        )
        con.execute(
            "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
            (user["id"], security.hash_token(token)),
        )
    return Response(status_code=204)
