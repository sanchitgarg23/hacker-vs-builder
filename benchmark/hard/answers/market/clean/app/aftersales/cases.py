"""The work of the support staff: they take a dispute, look at the whole order and decide."""
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, model_validator

from ..buying import cancellations, lines, orders, timeline
from ..core.db import Db
from ..core.errors import conflict, forbidden, missing
from ..core.fields import BodyId, Id, Page, Price, text
from ..core.paging import paged, window
from ..money import refunds
from ..people.accounts import User
from ..people.notifications import tell, tell_shop
from ..people.permissions import require_neutral
from . import disputes

router = APIRouter(prefix="/api/support/cases")

Status = Annotated[Literal["open", "in_review", "closed"], Query()]


class HandOver(BaseModel):
    user_id: BodyId
    note: text(1, 2000)


class Decision(BaseModel):
    outcome: Literal["pay back everything", "pay back a part", "nothing"]
    cents: Price | None = None
    message: text(1, 2000)

    @model_validator(mode="after")
    def complete(self):
        if (self.outcome == "pay back a part") != (self.cents is not None):
            raise ValueError("give an amount if, and only if, a part is paid back")
        return self


def find_mine(con, dispute_id: int, user: dict):
    """An undecided case that this person works on."""
    case = disputes.find(con, dispute_id)
    if case["status"] == "closed":
        raise conflict("This case is closed")
    if case["assigned_to"] != user["id"]:
        raise forbidden("Take this case first")
    return case


def case_json(con, case, user_id: int) -> dict:
    """The case, as this supporter may see it."""
    order = orders.find(con, case["order_id"])
    return {
        **disputes.dispute_json(con, case),
        "assigned_to": case["assigned_to"],
        "order": orders.order_json(con, order),
        "timeline": timeline.for_support(con, order["id"], user_id),
    }


def assign(con, case, user_id: int) -> None:
    require_neutral(con, user_id, case)
    con.execute(
        "UPDATE disputes SET status = 'in_review', assigned_to = ? WHERE id = ?",
        (user_id, case["id"]),
    )


def pay_back_all(con, part_id: int, reason: str) -> None:
    """Nothing more is sent, and the buyer gets back everything that is left."""
    if any(lines.waiting(line) for line in orders.lines_of(con, part_id)):
        cancellations.cancel_rest(con, part_id, "The support")
    part = orders.find_part(con, part_id)
    refunds.pay_back_part(con, part_id, part["total_cents"] - part["refunded_cents"], reason)


@router.get("")
def list_cases(db: Db, status: Status = "open", page: Page = 1):
    with db.read() as con:
        rows = con.execute(
            "SELECT id, shop_order_id AS part_id, status, assigned_to FROM disputes "
            "WHERE status = ? ORDER BY id LIMIT ? OFFSET ?",
            (status, *window(page)),
        ).fetchall()
    return paged(rows, page)


@router.get("/{dispute_id}")
def show_case(dispute_id: Id, db: Db, user: User):
    with db.read() as con:
        case = disputes.find(con, dispute_id)
        require_neutral(con, user["id"], case)
        return case_json(con, case, user["id"])


@router.post("/{dispute_id}/take")
def take_case(dispute_id: Id, db: Db, user: User):
    with db.write() as con:
        case = disputes.find(con, dispute_id)
        if case["status"] != "open":
            raise conflict("Somebody else works on this case")
        assign(con, case, user["id"])
        timeline.add(
            con, case["order_id"], f"{user['name']} took the case", case["shop_order_id"], internal=True
        )
        return case_json(con, disputes.find(con, dispute_id), user["id"])


@router.post("/{dispute_id}/notes", status_code=201)
def add_note(dispute_id: Id, body: disputes.Message, db: Db, user: User):
    """A note for colleagues."""
    with db.write() as con:
        case = find_mine(con, dispute_id, user)
        require_neutral(con, user["id"], case)
        text_ = f"{user['name']}: {body.text}"
        timeline.add(con, case["order_id"], text_, case["shop_order_id"], internal=True)
        return case_json(con, case, user["id"])


@router.post("/{dispute_id}/messages", status_code=201)
def write_message(dispute_id: Id, body: disputes.Message, db: Db, user: User):
    """A message that the buyer and the shop can read."""
    with db.write() as con:
        case = find_mine(con, dispute_id, user)
        require_neutral(con, user["id"], case)
        disputes.add_message(con, dispute_id, user["id"], "support", body.text)
        tell(con, case["buyer_id"], f"The support wrote about dispute {dispute_id}")
        tell_shop(con, case["shop_id"], f"The support wrote about dispute {dispute_id}")
        return case_json(con, case, user["id"])


@router.post("/{dispute_id}/hand-over")
def hand_over(dispute_id: Id, body: HandOver, db: Db, user: User):
    """Give the case to a colleague, with a few words about it."""
    with db.write() as con:
        case = find_mine(con, dispute_id, user)
        colleague = con.execute(
            "SELECT id, name FROM users WHERE id = ? AND role = 'support'", (body.user_id,)
        ).fetchone()
        if colleague is None:
            raise missing("Colleague")
        assign(con, case, colleague["id"])
        text_ = f"{user['name']} to {colleague['name']}: {body.note}"
        timeline.add(con, case["order_id"], text_, case["shop_order_id"], internal=True)
        tell(con, colleague["id"], f"You have a new case: dispute {dispute_id}")
        return case_json(con, disputes.find(con, dispute_id), user["id"])


@router.post("/{dispute_id}/decide")
def decide(dispute_id: Id, body: Decision, db: Db, user: User):
    with db.write() as con:
        case = find_mine(con, dispute_id, user)
        require_neutral(con, user["id"], case)
        part_id = case["shop_order_id"]
        if body.outcome == "pay back everything":
            pay_back_all(con, part_id, "Decided by the support")
        elif body.outcome == "pay back a part":
            refunds.pay_back_part(con, part_id, body.cents, "Decided by the support")
        disputes.add_message(con, dispute_id, user["id"], "support", body.message)
        disputes.close(con, case, body.outcome)
        tell(con, case["buyer_id"], f"Dispute {dispute_id} is decided: {body.outcome}")
        tell_shop(con, case["shop_id"], f"Dispute {dispute_id} is decided: {body.outcome}")
        return case_json(con, disputes.find(con, dispute_id), user["id"])
