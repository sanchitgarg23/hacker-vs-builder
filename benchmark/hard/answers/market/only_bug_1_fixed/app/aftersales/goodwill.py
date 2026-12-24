"""A shop can pay back a part of the price, for example for a scratch, and the buyer keeps the goods."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..buying import lines, orders
from ..core import audit, cents, idempotency
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import BodyId, Id, Price, text
from ..money import refunds
from ..people.accounts import User

router = APIRouter(prefix="/api/shops/{shop_id}/orders/{part_id}/refunds")


class Goodwill(BaseModel):
    line_id: BodyId
    cents: Price
    reason: text(1, 200)


@router.post("", status_code=201)
def pay_back_some(
    shop_id: Id, part_id: Id, body: Goodwill, db: Db, user: User, key: idempotency.Key = None
):
    action = f"goodwill:{part_id}"
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], action, key, body)
        if done is not None:
            return done
        orders.find_shop_part(con, part_id, shop_id)
        line = orders.find_line(con, part_id, body.line_id)
        if body.cents > lines.left(line):
            raise conflict(f"Only {cents.show(lines.left(line))} is left for this line")
        refunds.pay_back(con, part_id, [(line["id"], body.cents)], body.reason)
        details = f"order {part_id}: {cents.show(body.cents)}"
        audit.write(con, shop_id, user["id"], "paid something back", details)
        answer = orders.part_json(con, orders.find_part(con, part_id))
        return idempotency.remember(con, user["id"], action, key, body, answer)
