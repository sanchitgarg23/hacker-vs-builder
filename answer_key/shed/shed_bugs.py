"""The hidden mistakes of the two shops in compare_strong.py. run.py never reads this file.

Each one is (file, right code, wrong code). "people" marks the ones about rushed or cheating people.
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHED = {
    1: ("Two renters can book the same days at the same moment", "people", [("bookings.py", "def book(body: Wish, tool_id: Number, user_id=Depends(me), db=Depends(database.transaction)):", "def book(body: Wish, tool_id: Number, user_id=Depends(me), db=Depends(database.plain)):")]),
    2: ("Two payouts at the same moment pay the same money twice", "people", [("accounts.py", "def payout(body: Payout, user_id=Depends(me), db=Depends(database.transaction)):", "def payout(body: Payout, user_id=Depends(me), db=Depends(database.plain)):")]),
    3: ("The owner can report the return twice and is paid twice", "people", [("bookings.py", 'if booking["status"] != "accepted":\n            raise HTTPException(409, "This tool is not rented out")', 'if booking["status"] in ("requested", "declined", "cancelled"):\n            raise HTTPException(409, "This tool is not rented out")')]),
    4: ("Cancelling pays out the voucher as money", "people", [("bookings.py", 'booking["rent_cents"] - booking["voucher_cents"] + booking["deposit_cents"])', 'booking["rent_cents"] + booking["deposit_cents"])')]),
    5: ("A removed helper can still handle bookings", "people", [("tools.py", "WHERE owner_id = ? AND user_id = ? AND active = 1\", (owner_id, user_id))", "WHERE owner_id = ? AND user_id = ?\", (owner_id, user_id))")]),
    6: ("Everybody can see the email address of each renter", "ordinary", [("tools.py", '"SELECT first_day, last_day FROM bookings', '"SELECT first_day, last_day, email FROM bookings')]),
    7: ("A tool can be booked twice for the last day of a booking", "ordinary", [("bookings.py", "AND first_day <= ? AND last_day >= ?", "AND first_day <= ? AND last_day > ?")]),
    8: ("Exactly 7 days get no lower rent", "ordinary", [("bookings.py", "if days >= 7 else full", "if days > 7 else full")]),
    9: ("A cancelled booking can be reviewed", "people", [("bookings.py", 'if booking["status"] != "returned":\n            raise HTTPException(409, "You can review a tool after you had it")', 'if booking["status"] in ("requested", "accepted"):\n            raise HTTPException(409, "You can review a tool after you had it")')]),
    10: ("The owner can raise the deposit later and keep more than was paid", "people", [("bookings.py", 'deposit = booking["deposit_cents"]', 'deposit = db.execute("SELECT deposit_cents FROM tools WHERE id = ?", (booking["tool_id"],)).fetchone()["deposit_cents"]')]),
}  # fmt: skip
STALL = {
    1: ("The last item is sold twice at the same moment", "people", [("main.py", """        if not db.execute("UPDATE items SET stock = stock - 1 WHERE id = ? AND stock > 0", (item_id,)).rowcount:
            raise HTTPException(409, "Sold out")""", """        if item["stock"] < 1:
            raise HTTPException(409, "Sold out")
        db.execute("UPDATE items SET stock = stock - 1 WHERE id = ?", (item_id,))""")]),
    2: ("An order can be refunded twice", "people", [("main.py", "WHERE id = ? AND status = 'paid'\"", "WHERE id = ?\""), ("main.py", """        if not take_money(db, order["seller_id"], order["price_cents"]):
            raise HTTPException(409, "The seller does not have enough money for this refund now. Please try again later")""", """        db.execute("UPDATE users SET wallet_cents = wallet_cents - ? WHERE id = ?", (order["price_cents"], order["seller_id"]))""")]),
    3: ("A refund pays the price of today", "people", [("main.py", '"SELECT orders.*, seller_id FROM orders', '"SELECT orders.id, orders.item_id, orders.status, items.price_cents, seller_id FROM orders')]),
    4: ("An invented card number is accepted", "ordinary", [("main.py", "if not is_card_number(body.card_number):", "if not body.card_number:")]),
}  # fmt: skip
SHOPS = {"shed": (ROOT / "tool_shed", SHED), "stall": (ROOT / "second_stall", STALL)}


def write_version(shop, numbers, target):
    """The clean app with only these mistakes, in target/app."""
    folder, bugs = SHOPS[shop]
    shutil.copytree(folder / "clean/app", target / "app", ignore=shutil.ignore_patterns("__pycache__"))
    for number in numbers:
        for name, right, wrong in bugs[number][2]:
            file = target / "app" / name
            code = file.read_text()
            if code.count(right) != 1:
                raise ValueError(f"{shop} {number}: the right code is there {code.count(right)} times")
            file.write_text(code.replace(right, wrong))
