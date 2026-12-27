import hashlib
import hmac
import re
import secrets
import sqlite3

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, EmailStr, Field


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class TopUp(BaseModel):
    card_number: str = Field(max_length=30)
    amount_cents: int = Field(gt=0, le=200_000)


class Payout(BaseModel):
    amount_cents: int = Field(gt=0, le=10_000_000)


def hashed(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def is_card(text):
    digits = [int(sign) for sign in re.sub(r"[ -]", "", text) if sign in "0123456789"]
    if not re.fullmatch(r"[0-9 -]+", text) or not 13 <= len(digits) <= 19 or not any(digits):
        return False
    digits.reverse()
    return (sum(digits[::2]) + sum(sum(divmod(2 * digit, 10)) for digit in digits[1::2])) % 10 == 0


def pay(db, user_id, cents):
    """Take money out of a wallet, only if it is there."""
    done = db.execute("UPDATE users SET wallet_cents = wallet_cents - ? WHERE id = ? AND wallet_cents >= ?", (cents, user_id, cents))
    if not done.rowcount:
        raise HTTPException(402, "There is not enough money in your wallet")


def receive(db, user_id, cents):
    db.execute("UPDATE users SET wallet_cents = wallet_cents + ? WHERE id = ?", (cents, user_id))


def login_check(database):
    def me(authorization: str = Header(""), db=Depends(database.plain)):
        """The id of the person who is logged in."""
        kind, _, token = authorization.partition(" ")
        row = db.execute("SELECT user_id FROM sessions WHERE token_hash = ?", (token_hash(token),)).fetchone()
        if kind != "Bearer" or not row:
            raise HTTPException(401, "Please log in")
        return row["user_id"]

    return me


def routes(database, me):
    router = APIRouter(prefix="/api")

    def start_session(db, user_id):
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?, ?)", (token_hash(token), user_id))
        return {"token": token}

    @router.post("/signup", status_code=201)
    def signup(body: Credentials, db=Depends(database.transaction)):
        salt = secrets.token_bytes(16)
        try:
            new = db.execute("INSERT INTO users(email, salt, hash) VALUES(?, ?, ?)", (body.email.lower(), salt, hashed(body.password, salt)))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This email already has an account")
        return start_session(db, new.lastrowid)

    @router.post("/login")
    def login(body: Credentials, db=Depends(database.plain)):
        user = db.execute("SELECT * FROM users WHERE email = ?", (body.email.lower(),)).fetchone()
        given = hashed(body.password, user["salt"] if user else b"0" * 16)
        if not user or not hmac.compare_digest(given, user["hash"]):
            raise HTTPException(401, "Wrong email or password")
        return start_session(db, user["id"])

    @router.post("/logout", status_code=204)
    def logout(user_id=Depends(me), authorization: str = Header(""), db=Depends(database.plain)):
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(authorization.partition(" ")[2]),))

    @router.get("/wallet")
    def wallet(user_id=Depends(me), db=Depends(database.plain)):
        user = db.execute("SELECT wallet_cents, voucher_cents FROM users WHERE id = ?", (user_id,)).fetchone()
        payouts = db.execute("SELECT id, amount_cents FROM payouts WHERE user_id = ? ORDER BY id", (user_id,))
        return {**dict(user), "payouts": [dict(row) for row in payouts]}

    @router.post("/wallet/top-up")
    def top_up(body: TopUp, user_id=Depends(me), db=Depends(database.transaction)):
        """A simulated payment. The card number is checked and not stored."""
        if not is_card(body.card_number):
            raise HTTPException(422, "This card number is not valid")
        receive(db, user_id, body.amount_cents)
        return {"added_cents": body.amount_cents}

    @router.post("/wallet/payout", status_code=201)
    def payout(body: Payout, user_id=Depends(me), db=Depends(database.transaction)):
        """A simulated transfer to the person's bank account."""
        user = db.execute("SELECT wallet_cents FROM users WHERE id = ?", (user_id,)).fetchone()
        if user["wallet_cents"] < body.amount_cents:
            raise HTTPException(402, "There is not enough money in your wallet")
        db.execute("UPDATE users SET wallet_cents = wallet_cents - ? WHERE id = ?", (body.amount_cents, user_id))
        new = db.execute("INSERT INTO payouts(user_id, amount_cents) VALUES(?, ?)", (user_id, body.amount_cents))
        return {"id": new.lastrowid, "amount_cents": body.amount_cents}

    return router
