"""A small online store: accounts, products and orders."""
import hashlib
import hmac
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, EmailStr, Field

PAGE = Path(__file__).parent / "static" / "index.html"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    salt BLOB NOT NULL,
    password_hash BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    stock INTEGER NOT NULL CHECK (stock >= 0)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    address TEXT NOT NULL,
    total_cents INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS order_items (
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    price_cents INTEGER NOT NULL
);
"""

PRODUCTS = [
    (1, "Enamel mug", 1200, 50),
    (2, "Canvas tote bag", 1850, 30),
    (3, "Pocket notebook", 650, 100),
    (4, "Desk lamp", 4500, 5),
]


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class OrderLine(BaseModel):
    product_id: int = Field(ge=1, le=2**31)
    quantity: int = Field(ge=1, le=100, strict=True)


class NewOrder(BaseModel):
    address: str = Field(min_length=1, max_length=300)
    items: list[OrderLine] = Field(min_length=1, max_length=50)


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_app(db_path) -> FastAPI:
    db_path = str(db_path)

    @contextmanager
    def database():
        connection = sqlite3.connect(db_path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    setup = sqlite3.connect(db_path)
    setup.executescript(SCHEMA)
    setup.executemany("INSERT OR IGNORE INTO products VALUES (?, ?, ?, ?)", PRODUCTS)
    setup.commit()
    setup.close()

    app = FastAPI(title="Corner Store")

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, error: RequestValidationError):
        problems = [
            {"field": ".".join(str(part) for part in item["loc"][1:]), "message": item["msg"]}
            for item in error.errors()
        ]
        return JSONResponse({"detail": problems}, status_code=422)

    def bearer_token(authorization: str = Header(default="")) -> str:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Please log in")
        return token

    def current_user(token: str = Depends(bearer_token)) -> int:
        with database() as db:
            row = db.execute(
                "SELECT user_id FROM sessions WHERE token_hash = ?", (hash_token(token),)
            ).fetchone()
        if row is None:
            raise HTTPException(401, "Please log in")
        return row["user_id"]

    def start_session(db, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?, ?)", (hash_token(token), user_id))
        return token

    def order_json(db, order) -> dict:
        lines = db.execute(
            "SELECT product_id, name, quantity, order_items.price_cents FROM order_items "
            "JOIN products ON products.id = product_id WHERE order_id = ?",
            (order["id"],),
        ).fetchall()
        return {
            "id": order["id"],
            "address": order["address"],
            "total_cents": order["total_cents"],
            "created_at": order["created_at"],
            "items": [dict(line) for line in lines],
        }

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    @app.post("/api/signup", status_code=201)
    def signup(body: Credentials):
        salt = secrets.token_bytes(16)
        password_hash = hash_password(body.password, salt)
        with database() as db:
            try:
                user_id = db.execute(
                    "INSERT INTO users (email, salt, password_hash) VALUES (?, ?, ?)",
                    (body.email.lower(), salt, password_hash),
                ).lastrowid
            except sqlite3.IntegrityError:
                raise HTTPException(409, "This email already has an account")
            return {"token": start_session(db, user_id)}

    @app.post("/api/login")
    def login(body: Credentials):
        with database() as db:
            user = db.execute(
                "SELECT * FROM users WHERE email = ?", (body.email.lower(),)
            ).fetchone()
        salt = user["salt"] if user else b"\0" * 16
        given = hash_password(body.password, salt)
        if user is None or not hmac.compare_digest(given, user["password_hash"]):
            raise HTTPException(401, "Wrong email or password")
        with database() as db:
            return {"token": start_session(db, user["id"])}

    @app.post("/api/logout", status_code=204)
    def logout(token: str = Depends(bearer_token), user_id: int = Depends(current_user)):
        with database() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))
        return Response(status_code=204)

    @app.get("/api/products")
    def products():
        with database() as db:
            rows = db.execute("SELECT id, name, price_cents, stock FROM products ORDER BY id")
            return [dict(row) for row in rows]

    @app.post("/api/orders", status_code=201)
    def place_order(body: NewOrder, user_id: int = Depends(current_user)):
        address = body.address.strip()
        if not address:
            raise HTTPException(422, "Please give an address")
        quantities: dict[int, int] = {}
        for line in body.items:
            quantities[line.product_id] = quantities.get(line.product_id, 0) + line.quantity
        with database() as db:
            total = 0
            lines = []
            for product_id, quantity in quantities.items():
                product = db.execute(
                    "SELECT * FROM products WHERE id = ?", (product_id,)
                ).fetchone()
                if product is None:
                    raise HTTPException(404, "Product not found")
                if product["stock"] < quantity:
                    raise HTTPException(409, f"Not enough stock for {product['name']}")
                total += product["price_cents"] * quantity
                lines.append((product_id, quantity, product["price_cents"]))
            order_id = db.execute(
                "INSERT INTO orders (user_id, address, total_cents) VALUES (?, ?, ?)",
                (user_id, address, total),
            ).lastrowid
            for product_id, quantity, price_cents in lines:
                db.execute(
                    "INSERT INTO order_items VALUES (?, ?, ?, ?)",
                    (order_id, product_id, quantity, price_cents),
                )
                db.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?", (quantity, product_id)
                )
            order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            return order_json(db, order)

    @app.get("/api/orders")
    def my_orders(user_id: int = Depends(current_user)):
        with database() as db:
            rows = db.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY id", (user_id,)
            ).fetchall()
            return [order_json(db, row) for row in rows]

    @app.get("/api/orders/{order_id}")
    def one_order(order_id: int, user_id: int = Depends(current_user)):
        if not 1 <= order_id < 2**63:
            raise HTTPException(404, "Order not found")
        with database() as db:
            order = db.execute(
                "SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id)
            ).fetchone()
            if order is None:
                raise HTTPException(404, "Order not found")
            return order_json(db, order)

    return app
