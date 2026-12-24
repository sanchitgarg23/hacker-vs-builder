"""Work in the warehouses: new goods, counting, broken pieces and moving goods around."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..catalog import variants
from ..core import audit, idempotency
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import BodyId, Id, text, whole
from ..people.accounts import User
from ..shops import warehouses
from . import levels, moves

MOST_ON_HAND = 1_000_000

router = APIRouter(prefix="/api/shops/{shop_id}/variants/{variant_id}")

Pieces = whole(1, 100_000)


class Delivery(BaseModel):
    warehouse_id: BodyId
    quantity: Pieces
    note: text(0, 200) = ""


class Count(BaseModel):
    warehouse_id: BodyId
    counted: whole(0, MOST_ON_HAND)


class WriteOff(BaseModel):
    warehouse_id: BodyId
    quantity: Pieces
    reason: text(1, 200)


class Transfer(BaseModel):
    from_id: BodyId
    to_id: BodyId
    quantity: Pieces


def check_place(con, shop_id: int, variant_id: int, warehouse_id: int):
    """The variant, the warehouse and the level, if they belong to this shop."""
    variant = variants.find(con, shop_id, variant_id)
    warehouse = warehouses.find(con, shop_id, warehouse_id)
    return variant, warehouse, levels.level(con, variant_id, warehouse_id)


@router.post("/receive", status_code=201)
def receive(
    shop_id: Id, variant_id: Id, body: Delivery, db: Db, user: User, key: idempotency.Key = None
):
    """New goods from a supplier."""
    action = f"receive:{variant_id}"
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], action, key, body)
        if done is not None:
            return done["levels"]
        variant, warehouse, level = check_place(con, shop_id, variant_id, body.warehouse_id)
        if not warehouse["active"]:
            raise conflict("This warehouse is not active")
        if level["on_hand"] + body.quantity > MOST_ON_HAND:
            raise conflict("This is more than a warehouse can hold")
        reason = f"received: {body.note}" if body.note else "received"
        moves.move(con, variant_id, body.warehouse_id, body.quantity, reason)
        audit.write(con, shop_id, user["id"], "received goods", f"{body.quantity} x {variant['sku']}")
        answer = {"levels": levels.by_warehouse(con, variant_id)}
        return idempotency.remember(con, user["id"], action, key, body, answer)["levels"]


@router.post("/count")
def count(
    shop_id: Id, variant_id: Id, body: Count, db: Db, user: User, key: idempotency.Key = None
):
    """Somebody counted the shelf. The difference becomes a move."""
    action = f"count:{variant_id}"
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], action, key, body)
        if done is not None:
            return done["levels"]
        variant, _, level = check_place(con, shop_id, variant_id, body.warehouse_id)
        if body.counted < level["reserved"]:
            raise conflict(f"{level['reserved']} pieces are promised to buyers")
        change = body.counted - level["on_hand"]
        if change:
            moves.move(con, variant_id, body.warehouse_id, change, "counted")
            audit.write(con, shop_id, user["id"], "counted stock", f"{variant['sku']}: {change:+d}")
        answer = {"levels": levels.by_warehouse(con, variant_id)}
        return idempotency.remember(con, user["id"], action, key, body, answer)["levels"]


@router.post("/write-off")
def write_off(
    shop_id: Id, variant_id: Id, body: WriteOff, db: Db, user: User, key: idempotency.Key = None
):
    """Pieces that are broken or lost."""
    action = f"write-off:{variant_id}"
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], action, key, body)
        if done is not None:
            return done["levels"]
        variant, _, level = check_place(con, shop_id, variant_id, body.warehouse_id)
        if body.quantity > level["on_hand"] - level["reserved"]:
            raise conflict("There are not so many free pieces")
        moves.move(con, variant_id, body.warehouse_id, -body.quantity, f"written off: {body.reason}")
        audit.write(con, shop_id, user["id"], "wrote off goods", f"{body.quantity} x {variant['sku']}")
        answer = {"levels": levels.by_warehouse(con, variant_id)}
        return idempotency.remember(con, user["id"], action, key, body, answer)["levels"]


@router.post("/transfer")
def transfer(
    shop_id: Id, variant_id: Id, body: Transfer, db: Db, user: User, key: idempotency.Key = None
):
    """From one warehouse of the shop to another one."""
    action = f"transfer:{variant_id}"
    with db.write() as con:
        done = idempotency.earlier(con, user["id"], action, key, body)
        if done is not None:
            return done["levels"]
        if body.from_id == body.to_id:
            raise conflict("Choose two different warehouses")
        variant, source, level = check_place(con, shop_id, variant_id, body.from_id)
        _, target, there = check_place(con, shop_id, variant_id, body.to_id)
        if not target["active"]:
            raise conflict("This warehouse is not active")
        if body.quantity > level["on_hand"] - level["reserved"]:
            raise conflict("There are not so many free pieces")
        if there["on_hand"] + body.quantity > MOST_ON_HAND:
            raise conflict("This is more than a warehouse can hold")
        moves.move(con, variant_id, body.from_id, -body.quantity, f"moved to {target['name']}")
        moves.move(con, variant_id, body.to_id, body.quantity, f"moved from {source['name']}")
        audit.write(con, shop_id, user["id"], "moved goods", f"{body.quantity} x {variant['sku']}")
        answer = {"levels": levels.by_warehouse(con, variant_id)}
        return idempotency.remember(con, user["id"], action, key, body, answer)["levels"]
