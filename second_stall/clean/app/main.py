"""A small market for second-hand things. Everybody has a wallet, can offer things and can buy them."""
import hashlib
import hmac
import re
import secrets
import sqlite3
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, Field

TABLES = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, salt BLOB, hash BLOB, wallet_cents INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, seller_id INTEGER NOT NULL, title TEXT NOT NULL, price_cents INTEGER NOT NULL, stock INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL, buyer_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'paid', title TEXT, price_cents INTEGER);
"""


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class TopUp(BaseModel):
    card_number: str = Field(min_length=12, max_length=23)
    amount_cents: int = Field(gt=0, le=100_000)


class Item(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    price_cents: int = Field(gt=0, le=1_000_000)
    stock: int = Field(ge=0, le=1000)


def hashed(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def is_card_number(text):
    """12 to 19 digits, perhaps with spaces or hyphens, and a correct check digit (Luhn)."""
    number = re.sub(r"[ -]", "", text)
    if not re.fullmatch(r"[1-9][0-9]{11,18}", number):
        return False
    digits = [int(digit) for digit in reversed(number)]
    return (sum(digits[::2]) + sum(sum(divmod(2 * digit, 10)) for digit in digits[1::2])) % 10 == 0


def take_money(db, user_id, cents):
    """Takes the money only if the wallet has enough. Returns whether it did."""
    return db.execute("UPDATE users SET wallet_cents = wallet_cents - ? WHERE id = ? AND wallet_cents >= ?", (cents, user_id, cents)).rowcount == 1


def upgrade(con):
    """Orders in an older database have no title and price of their own yet. The item's are the best that is known."""
    columns = {row["name"] for row in con.execute("PRAGMA table_info(orders)")}
    for name, kind in (("title", "TEXT"), ("price_cents", "INTEGER")):
        if name not in columns:
            con.execute(f"ALTER TABLE orders ADD COLUMN {name} {kind}")
            con.execute(f"UPDATE orders SET {name} = (SELECT {name} FROM items WHERE items.id = item_id)")
    con.commit()


def create_app(db_path):
    app = FastAPI()

    def connect():
        con = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    setup = connect()
    setup.executescript(TABLES)
    upgrade(setup)
    setup.close()

    def database():
        con = connect()
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def me(authorization: str = Header(""), db=Depends(database)):
        token = authorization.removeprefix("Bearer ")
        user = db.execute("SELECT users.*, token FROM users JOIN sessions ON user_id = users.id WHERE token = ?", (token,)).fetchone()
        if not user:
            raise HTTPException(401, "Please log in")
        return user

    def start_session(db, user_id):
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?, ?)", (token, user_id))
        return {"token": token}

    @app.get("/")
    def page():
        return FileResponse(Path(__file__).parent / "static/index.html")

    @app.post("/api/signup", status_code=201)
    def signup(body: Credentials, db=Depends(database)):
        salt = secrets.token_bytes(16)
        try:
            new = db.execute("INSERT INTO users(email, salt, hash) VALUES(?, ?, ?)", (body.email.lower(), salt, hashed(body.password, salt)))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This email already has an account")
        return start_session(db, new.lastrowid)

    @app.post("/api/login")
    def login(body: Credentials, db=Depends(database)):
        user = db.execute("SELECT * FROM users WHERE email = ?", (body.email.lower(),)).fetchone()
        given = hashed(body.password, user["salt"] if user else b"0" * 16)
        if not user or not hmac.compare_digest(given, user["hash"]):
            raise HTTPException(401, "Wrong email or password")
        return start_session(db, user["id"])

    @app.post("/api/logout", status_code=204)
    def logout(user=Depends(me), db=Depends(database)):
        db.execute("DELETE FROM sessions WHERE token = ?", (user["token"],))

    @app.get("/api/wallet")
    def wallet(user=Depends(me)):
        return {"wallet_cents": user["wallet_cents"]}

    @app.post("/api/wallet/top-up")
    def top_up(body: TopUp, user=Depends(me), db=Depends(database)):
        """Simulated payment. The number is not stored."""
        if not is_card_number(body.card_number):
            raise HTTPException(422, "This card number is not valid")
        db.execute("UPDATE users SET wallet_cents = wallet_cents + ? WHERE id = ?", (body.amount_cents, user["id"]))
        return {"wallet_cents": user["wallet_cents"] + body.amount_cents}

    @app.get("/api/items")
    def items(db=Depends(database)):
        return [dict(row) for row in db.execute("SELECT id, title, price_cents, stock FROM items ORDER BY id")]

    @app.post("/api/items", status_code=201)
    def offer(body: Item, user=Depends(me), db=Depends(database)):
        new = db.execute("INSERT INTO items(seller_id, title, price_cents, stock) VALUES(?, ?, ?, ?)", (user["id"], body.title, body.price_cents, body.stock))
        return {"id": new.lastrowid, **body.model_dump()}

    @app.put("/api/items/{item_id}")
    def change(item_id: int, body: Item, user=Depends(me), db=Depends(database)):
        done = db.execute("UPDATE items SET title = ?, price_cents = ?, stock = ? WHERE id = ? AND seller_id = ?",
                          (body.title, body.price_cents, body.stock, item_id, user["id"]))  # fmt: skip
        if not done.rowcount:
            raise HTTPException(404, "You have no such item")
        return {"id": item_id, **body.model_dump()}

    @app.post("/api/items/{item_id}/buy", status_code=201)
    def buy(item_id: int, user=Depends(me), db=Depends(database)):
        item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not item:
            raise HTTPException(404, "There is no such item")
        if item["seller_id"] == user["id"]:
            raise HTTPException(409, "This is your own item")
        # Each update checks and changes in one step. An error rolls back everything in this request.
        if not db.execute("UPDATE items SET stock = stock - 1 WHERE id = ? AND stock > 0", (item_id,)).rowcount:
            raise HTTPException(409, "Sold out")
        if not take_money(db, user["id"], item["price_cents"]):
            raise HTTPException(402, "There is not enough money in your wallet")
        db.execute("UPDATE users SET wallet_cents = wallet_cents + ? WHERE id = ?", (item["price_cents"], item["seller_id"]))
        order = db.execute("INSERT INTO orders(item_id, buyer_id, title, price_cents) VALUES(?, ?, ?, ?)",
                           (item_id, user["id"], item["title"], item["price_cents"]))  # fmt: skip
        return {"id": order.lastrowid, "item_id": item_id, "status": "paid"}

    @app.get("/api/orders")
    def orders(user=Depends(me), db=Depends(database)):
        return [dict(row) for row in db.execute(
            "SELECT id, item_id, title, status FROM orders WHERE buyer_id = ? ORDER BY id", (user["id"],))]  # fmt: skip

    @app.post("/api/orders/{order_id}/refund")
    def refund(order_id: int, user=Depends(me), db=Depends(database)):
        order = db.execute("SELECT orders.*, seller_id FROM orders JOIN items ON items.id = item_id WHERE orders.id = ? AND buyer_id = ?",
                           (order_id, user["id"])).fetchone()  # fmt: skip
        if not order:
            raise HTTPException(404, "You have no such order")
        if not db.execute("UPDATE orders SET status = 'refunded' WHERE id = ? AND status = 'paid'", (order_id,)).rowcount:
            raise HTTPException(409, "This order is already refunded")
        if not take_money(db, order["seller_id"], order["price_cents"]):
            raise HTTPException(409, "The seller does not have enough money for this refund now. Please try again later")
        db.execute("UPDATE items SET stock = stock + 1 WHERE id = ?", (order["item_id"],))
        db.execute("UPDATE users SET wallet_cents = wallet_cents + ? WHERE id = ?", (order["price_cents"], user["id"]))
        return {"id": order_id, "status": "refunded"}

    return app
