from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, EmailStr, Field

Number = Annotated[int, Path(ge=1, le=2**62)]


class Tool(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    day_cents: int = Field(gt=0, le=100_000)
    deposit_cents: int = Field(ge=0, le=500_000)


class Helper(BaseModel):
    email: EmailStr


def handles(db, user_id, owner_id):
    """May this person handle the owner's bookings?"""
    if user_id == owner_id:
        return True
    return bool(db.execute("SELECT 1 FROM helpers WHERE owner_id = ? AND user_id = ? AND active = 1", (owner_id, user_id)).fetchone())


def routes(database, me):
    router = APIRouter(prefix="/api")

    @router.get("/tools")
    def tools(db=Depends(database.plain)):
        return [dict(row) for row in db.execute(
            "SELECT tools.id, tools.title, day_cents, deposit_cents, ROUND(AVG(stars), 1) AS stars, COUNT(stars) AS reviews "
            "FROM tools LEFT JOIN reviews ON tool_id = tools.id GROUP BY tools.id ORDER BY tools.id")]  # fmt: skip

    @router.get("/tools/{tool_id}")
    def one_tool(tool_id: Number, db=Depends(database.plain)):
        """The tool with its reviews, and the days on which it is taken."""
        tool = db.execute("SELECT id, title, day_cents, deposit_cents FROM tools WHERE id = ?", (tool_id,)).fetchone()
        if not tool:
            raise HTTPException(404, "There is no such tool")
        taken = db.execute(
            "SELECT first_day, last_day FROM bookings JOIN users ON users.id = renter_id "
            "WHERE tool_id = ? AND status IN ('requested', 'accepted') ORDER BY first_day", (tool_id,))  # fmt: skip
        reviews = db.execute("SELECT stars, text FROM reviews WHERE tool_id = ? ORDER BY booking_id", (tool_id,))
        return {**dict(tool), "taken": [dict(row) for row in taken], "reviews": [dict(row) for row in reviews]}

    @router.post("/tools", status_code=201)
    def add(body: Tool, user_id=Depends(me), db=Depends(database.transaction)):
        new = db.execute("INSERT INTO tools(owner_id, title, day_cents, deposit_cents) VALUES(?, ?, ?, ?)",
                         (user_id, body.title, body.day_cents, body.deposit_cents))  # fmt: skip
        return {"id": new.lastrowid, **body.model_dump()}

    @router.put("/tools/{tool_id}")
    def change(body: Tool, tool_id: Number, user_id=Depends(me), db=Depends(database.transaction)):
        """New prices count for later bookings."""
        done = db.execute("UPDATE tools SET title = ?, day_cents = ?, deposit_cents = ? WHERE id = ? AND owner_id = ?",
                          (body.title, body.day_cents, body.deposit_cents, tool_id, user_id))  # fmt: skip
        if not done.rowcount:
            raise HTTPException(404, "You have no such tool")
        return {"id": tool_id, **body.model_dump()}

    @router.get("/helpers")
    def my_helpers(user_id=Depends(me), db=Depends(database.plain)):
        rows = db.execute("SELECT email FROM helpers JOIN users ON users.id = user_id WHERE owner_id = ? AND active = 1 ORDER BY email", (user_id,))
        return [row["email"] for row in rows]

    @router.post("/helpers", status_code=204)
    def add_helper(body: Helper, user_id=Depends(me), db=Depends(database.transaction)):
        helper = db.execute("SELECT id FROM users WHERE email = ?", (body.email.lower(),)).fetchone()
        if not helper or helper["id"] == user_id:
            raise HTTPException(404, "There is no other account with this email")
        db.execute("INSERT INTO helpers(owner_id, user_id) VALUES(?, ?) ON CONFLICT DO UPDATE SET active = 1", (user_id, helper["id"]))

    @router.post("/helpers/remove", status_code=204)
    def remove_helper(body: Helper, user_id=Depends(me), db=Depends(database.transaction)):
        db.execute("UPDATE helpers SET active = 0 WHERE owner_id = ? AND user_id = (SELECT id FROM users WHERE email = ?)", (user_id, body.email.lower()))

    return router
