"""A very small site that does everything right: people keep a list of notes. For testing the checks of ready.py."""
import hashlib
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi import Path as InPath
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, EmailStr, Field

TABLES = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS tries(email TEXT PRIMARY KEY, wrong INTEGER NOT NULL, until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT NOT NULL);
"""


class Account(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class Item(BaseModel):
    text: str = Field(min_length=1, max_length=200)


def quick(token):
    return hashlib.sha256(token.encode()).hexdigest()


def slow(password, salt):
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()


def clean(text):
    try:
        text.encode()
    except UnicodeEncodeError:
        raise HTTPException(422, "This text cannot be read.")
    return text


def create_app(db_path):
    app = FastAPI()

    @app.exception_handler(RequestValidationError)
    def invalid(request, problem):  # the usual answer repeats the input, and crashes if that is NaN
        return JSONResponse({"detail": "Check what you typed."}, 422)

    @contextmanager
    def db():
        con = sqlite3.connect(db_path, timeout=20, isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.execute("COMMIT")
        finally:
            con.close()

    with sqlite3.connect(db_path) as con:
        con.executescript(TABLES)
        if os.environ.get("SAMPLE_DATA") != "off" and not con.execute("SELECT 1 FROM items").fetchone():
            con.executemany("INSERT INTO items(text) VALUES(?)", [("Buy milk",), ("Call Mum",), ("Water the plants",)])
    con.close()

    def user_of(authorization: str = Header("")):
        with db() as con:
            row = con.execute("SELECT user_id FROM sessions WHERE token=?", (quick(authorization.removeprefix("Bearer ")),)).fetchone()
        if not row:
            raise HTTPException(401, "Please log in.")
        return row[0]

    def session(con, user):
        token = secrets.token_urlsafe(32)
        con.execute("INSERT INTO sessions VALUES(?,?)", (quick(token), user))
        return {"token": token}

    @app.get("/")
    def page():
        return FileResponse(Path(__file__).parent / "static/index.html")

    @app.get("/api/about-site")
    def about():
        return {"name": os.environ.get("OWNER_NAME", ""), "contact": os.environ.get("OWNER_CONTACT", "")}

    @app.post("/api/signup", status_code=201)
    def signup(account: Account):
        stored = slow(clean(account.password), secrets.token_hex(8))
        with db() as con:
            if con.execute("SELECT 1 FROM users WHERE email=?", (account.email,)).fetchone():
                raise HTTPException(409, "This account exists.")
            return session(con, con.execute("INSERT INTO users(email,password) VALUES(?,?)", (account.email, stored)).lastrowid)

    @app.post("/api/login")
    def login(account: Account):
        clean(account.password)
        with db() as con:
            wrong, until = con.execute("SELECT wrong, until FROM tries WHERE email=?", (account.email,)).fetchone() or (0, 0)
            user = con.execute("SELECT id, password FROM users WHERE email=?", (account.email,)).fetchone()
        if until > time.time():
            raise HTTPException(429, "Too many tries.")
        right = user and user[1] == slow(account.password, user[1].split("$")[0])
        with db() as con:
            if right:
                con.execute("DELETE FROM tries WHERE email=?", (account.email,))
                return session(con, user[0])
            con.execute("INSERT OR REPLACE INTO tries VALUES(?,?,?)", (account.email, wrong + 1, time.time() + 900 if wrong >= 4 else 0))
        raise HTTPException(401, "Wrong email or password.")

    @app.post("/api/logout", status_code=204)
    def logout(authorization: str = Header(""), user=Depends(user_of)):
        with db() as con:
            con.execute("DELETE FROM sessions WHERE token=?", (quick(authorization.removeprefix("Bearer ")),))
        return Response(status_code=204)

    @app.get("/api/items")
    def items(user=Depends(user_of)):
        with db() as con:
            return [{"id": i, "text": t} for i, t in con.execute("SELECT id, text FROM items WHERE user_id=?", (user,))]

    @app.post("/api/items", status_code=201)
    def add(item: Item, user=Depends(user_of)):
        with db() as con:
            return {"id": con.execute("INSERT INTO items(user_id,text) VALUES(?,?)", (user, clean(item.text))).lastrowid}

    @app.delete("/api/items/{number}", status_code=204)
    def remove(number: Annotated[int, InPath(ge=1, le=10**12)], user=Depends(user_of)):
        with db() as con:
            if not con.execute("DELETE FROM items WHERE id=? AND user_id=?", (number, user)).rowcount:
                raise HTTPException(404, "There is no such note.")
        return Response(status_code=204)

    return app
