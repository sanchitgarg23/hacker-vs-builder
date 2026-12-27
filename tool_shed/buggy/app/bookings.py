from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .accounts import pay, receive
from .tools import Number, handles


class Wish(BaseModel):
    first_day: date
    last_day: date
    use_voucher: bool = False


class Back(BaseModel):
    damage_cents: int = Field(0, ge=0, le=500_000)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class Review(BaseModel):
    stars: int = Field(ge=1, le=5)
    text: str = Field("", max_length=1000)


SHOWN = ("id", "tool_id", "title", "first_day", "last_day", "rent_cents", "voucher_cents", "deposit_cents", "damage_cents", "status")


def rent(day_cents, days):
    full = day_cents * days
    return full * 90 // 100 if days > 7 else full


def routes(database, me):
    router = APIRouter(prefix="/api")

    def find(db, booking_id, user_id):
        """A booking for the renter, the owner and the owner's helpers. Nobody else learns that it exists."""
        row = db.execute("SELECT bookings.*, owner_id FROM bookings JOIN tools ON tools.id = tool_id WHERE bookings.id = ?", (booking_id,)).fetchone()
        if not row or user_id != row["renter_id"] and not handles(db, user_id, row["owner_id"]):
            raise HTTPException(404, "There is no such booking")
        return row

    def handled(db, booking_id, user_id):
        booking = find(db, booking_id, user_id)
        if not handles(db, user_id, booking["owner_id"]):
            raise HTTPException(403, "Only the owner and the owner's helpers can do this")
        return booking

    def give_back(db, booking, status):
        """End a booking that did not take place."""
        receive(db, booking["renter_id"], booking["rent_cents"] + booking["deposit_cents"])
        db.execute("UPDATE users SET voucher_cents = voucher_cents + ? WHERE id = ?", (booking["voucher_cents"], booking["renter_id"]))
        db.execute("UPDATE bookings SET status = ? WHERE id = ?", (status, booking["id"]))
        return {"id": booking["id"], "status": status}

    @router.post("/tools/{tool_id}/bookings", status_code=201)
    def book(body: Wish, tool_id: Number, user_id=Depends(me), db=Depends(database.plain)):
        tool = db.execute("SELECT * FROM tools WHERE id = ?", (tool_id,)).fetchone()
        if not tool:
            raise HTTPException(404, "There is no such tool")
        if tool["owner_id"] == user_id:
            raise HTTPException(409, "This is your own tool")
        today = date.today()
        if not today <= body.first_day <= body.last_day <= today + timedelta(days=365):
            raise HTTPException(422, "Choose days from today on, at most a year ahead")
        first, last = body.first_day.isoformat(), body.last_day.isoformat()
        if db.execute("SELECT 1 FROM bookings WHERE tool_id = ? AND status IN ('requested', 'accepted') AND first_day <= ? AND last_day > ?",
                      (tool_id, last, first)).fetchone():  # fmt: skip
            raise HTTPException(409, "The tool is taken on these days")
        price = rent(tool["day_cents"], (body.last_day - body.first_day).days + 1)
        voucher = 0
        if body.use_voucher:
            voucher = min(price, db.execute("SELECT voucher_cents FROM users WHERE id = ?", (user_id,)).fetchone()["voucher_cents"])
            db.execute("UPDATE users SET voucher_cents = voucher_cents - ? WHERE id = ?", (voucher, user_id))
        pay(db, user_id, price - voucher + tool["deposit_cents"])
        new = db.execute(
            "INSERT INTO bookings(tool_id, renter_id, first_day, last_day, title, rent_cents, voucher_cents, deposit_cents) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (tool_id, user_id, first, last, tool["title"], price, voucher, tool["deposit_cents"]))  # fmt: skip
        return {"id": new.lastrowid, "rent_cents": price, "voucher_cents": voucher, "deposit_cents": tool["deposit_cents"], "status": "requested"}

    @router.get("/bookings")
    def my_bookings(user_id=Depends(me), db=Depends(database.plain)):
        rows = db.execute(
            "SELECT bookings.*, owner_id FROM bookings JOIN tools ON tools.id = tool_id WHERE renter_id = ? OR owner_id = ? "
            "OR owner_id IN (SELECT owner_id FROM helpers WHERE user_id = ? AND active = 1) ORDER BY bookings.id", (user_id, user_id, user_id))  # fmt: skip
        return [{**{key: row[key] for key in SHOWN}, "mine": row["renter_id"] == user_id} for row in rows]

    @router.get("/bookings/{booking_id}")
    def one_booking(booking_id: Number, user_id=Depends(me), db=Depends(database.plain)):
        booking = find(db, booking_id, user_id)
        messages = db.execute("SELECT sender_id = ? AS mine, text FROM messages WHERE booking_id = ? ORDER BY id", (user_id, booking_id))
        return {**{key: booking[key] for key in SHOWN}, "messages": [{"mine": bool(row["mine"]), "text": row["text"]} for row in messages]}

    @router.post("/bookings/{booking_id}/messages", status_code=201)
    def write(body: Message, booking_id: Number, user_id=Depends(me), db=Depends(database.transaction)):
        find(db, booking_id, user_id)
        db.execute("INSERT INTO messages(booking_id, sender_id, text) VALUES(?, ?, ?)", (booking_id, user_id, body.text))
        return {"text": body.text}

    @router.post("/bookings/{booking_id}/accept")
    def accept(booking_id: Number, user_id=Depends(me), db=Depends(database.transaction)):
        booking = handled(db, booking_id, user_id)
        if booking["status"] != "requested":
            raise HTTPException(409, "This booking is not waiting for an answer")
        db.execute("UPDATE bookings SET status = 'accepted' WHERE id = ?", (booking_id,))
        return {"id": booking_id, "status": "accepted"}

    @router.post("/bookings/{booking_id}/decline")
    def decline(booking_id: Number, user_id=Depends(me), db=Depends(database.transaction)):
        booking = handled(db, booking_id, user_id)
        if booking["status"] != "requested":
            raise HTTPException(409, "This booking is not waiting for an answer")
        return give_back(db, booking, "declined")

    @router.post("/bookings/{booking_id}/cancel")
    def cancel(booking_id: Number, user_id=Depends(me), db=Depends(database.transaction)):
        booking = find(db, booking_id, user_id)
        if booking["renter_id"] != user_id:
            raise HTTPException(403, "Only the renter can cancel")
        if booking["status"] not in ("requested", "accepted"):
            raise HTTPException(409, "This booking has ended")
        if booking["status"] == "accepted" and date.today().isoformat() >= booking["first_day"]:
            raise HTTPException(409, "The rental has begun")
        return give_back(db, booking, "cancelled")

    @router.post("/bookings/{booking_id}/returned")
    def returned(body: Back, booking_id: Number, user_id=Depends(me), db=Depends(database.transaction)):
        """The tool is back. The owner gets the rent and what is kept for damage, the renter gets the rest of the deposit."""
        booking = handled(db, booking_id, user_id)
        if booking["status"] in ("requested", "declined", "cancelled"):
            raise HTTPException(409, "This tool is not rented out")
        deposit = db.execute("SELECT deposit_cents FROM tools WHERE id = ?", (booking["tool_id"],)).fetchone()["deposit_cents"]
        if body.damage_cents > deposit:
            raise HTTPException(422, "You can keep at most the deposit")
        receive(db, booking["owner_id"], booking["rent_cents"] + body.damage_cents)
        receive(db, booking["renter_id"], booking["deposit_cents"] - body.damage_cents)
        db.execute("UPDATE bookings SET status = 'returned', damage_cents = ? WHERE id = ?", (body.damage_cents, booking_id))
        return {"id": booking_id, "status": "returned", "damage_cents": body.damage_cents}

    @router.post("/bookings/{booking_id}/review", status_code=201)
    def review(body: Review, booking_id: Number, user_id=Depends(me), db=Depends(database.transaction)):
        booking = find(db, booking_id, user_id)
        if booking["renter_id"] != user_id:
            raise HTTPException(403, "Only the renter can review")
        if booking["status"] in ("requested", "accepted"):
            raise HTTPException(409, "You can review a tool after you had it")
        if db.execute("SELECT 1 FROM reviews WHERE booking_id = ?", (booking_id,)).fetchone():
            raise HTTPException(409, "You reviewed this booking already")
        db.execute("INSERT INTO reviews VALUES(?, ?, ?, ?)", (booking_id, booking["tool_id"], body.stars, body.text))
        return body.model_dump()

    return router
