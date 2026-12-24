"""The simulated bank. No real money, no real cards, no connection to anything outside.

The bank keeps its own list of what it moved. The shop only ever gets the bank's token for a card.
"""
import re
from datetime import datetime, timezone

from fastapi import HTTPException

from . import clock, security

ALWAYS_DECLINED = {"4000000000000002"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS bank_cards (
    token TEXT PRIMARY KEY,
    brand TEXT NOT NULL,
    last4 TEXT NOT NULL,
    expiry_month INTEGER NOT NULL,
    expiry_year INTEGER NOT NULL,
    works INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS bank_moves (
    reference TEXT PRIMARY KEY,
    card_token TEXT NOT NULL REFERENCES bank_cards(token),
    amount_cents INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
"""


def brand_of(number: str) -> str:
    if number.startswith("4"):
        return "Visa"
    if number.startswith(("34", "37")):
        return "American Express"
    if "51" <= number[:2] <= "55" or "2221" <= number[:4] <= "2720":
        return "Mastercard"
    return "Card"


def is_card_number(number: str) -> bool:
    """13 to 19 digits with a correct check digit."""
    if not re.fullmatch(r"[0-9]{13,19}", number) or not int(number):
        return False
    digits = [int(digit) for digit in reversed(number)]
    doubled = [d * 2 - 9 if d > 4 else d * 2 for d in digits[1::2]]
    return (sum(digits[::2]) + sum(doubled)) % 10 == 0


def has_expired(month: int, year: int) -> bool:
    """A card works until the end of its month."""
    today = datetime.fromtimestamp(clock.now(), timezone.utc)
    return (year, month) < (today.year, today.month)


def register(con, card) -> str:
    """Check a card and get the bank's token for it. The number and the security code are not kept."""
    number = re.sub(r"[ -]", "", card.number)
    if not is_card_number(number):
        raise HTTPException(422, "Please check the card number")
    if has_expired(card.expiry_month, card.expiry_year):
        raise HTTPException(422, "This card has expired")
    brand = brand_of(number)
    if len(card.security_code) != (4 if brand == "American Express" else 3):
        raise HTTPException(422, "Please check the security code")
    token = security.new_token()
    con.execute(
        "INSERT INTO bank_cards VALUES (?, ?, ?, ?, ?, ?)",
        (token, brand, number[-4:], card.expiry_month, card.expiry_year, number not in ALWAYS_DECLINED),
    )
    return token


def find_card(con, token: str):
    return con.execute("SELECT * FROM bank_cards WHERE token = ?", (token,)).fetchone()


def _move(con, token: str, amount_cents: int) -> str:
    reference = security.new_token()
    con.execute(
        "INSERT INTO bank_moves VALUES (?, ?, ?, ?)", (reference, token, amount_cents, clock.now())
    )
    return reference


def charge(con, token: str, amount_cents: int) -> str | None:
    """The reference of the payment, or None if the bank declines the card."""
    card = find_card(con, token)
    if not card["works"] or has_expired(card["expiry_month"], card["expiry_year"]):
        return None
    return _move(con, token, amount_cents)


def pay_back(con, token: str, amount_cents: int) -> str:
    return _move(con, token, -amount_cents)
