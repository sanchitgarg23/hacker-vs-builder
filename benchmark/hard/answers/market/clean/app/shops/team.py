"""The team of a shop: roles, leaving and handing the shop over."""
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel

from ..core import audit, clock
from ..core.db import Db
from ..core.errors import conflict, forbidden, missing
from ..core.fields import BodyId, Id
from ..people.accounts import User
from ..people.notifications import tell
from ..people.permissions import MANAGERS, require_owner, require_team, role_in
from . import invitations

router = APIRouter(prefix="/api/shops/{shop_id}")


class RoleChange(BaseModel):
    role: Literal["manager", "packer"]


class NewOwner(BaseModel):
    user_id: BodyId


def member_json(row) -> dict:
    return {
        "user_id": row["user_id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "since": clock.iso(row["joined_at"]),
    }


def list_members(con, shop_id: int) -> list[dict]:
    rows = con.execute(
        "SELECT shop_members.*, users.name, users.email FROM shop_members "
        "JOIN users ON users.id = user_id WHERE shop_id = ? ORDER BY joined_at, user_id",
        (shop_id,),
    ).fetchall()
    return [member_json(row) for row in rows]


def set_role(con, shop_id: int, user_id: int, role: str) -> None:
    con.execute(
        "UPDATE shop_members SET role = ? WHERE shop_id = ? AND user_id = ?",
        (role, shop_id, user_id),
    )


@router.get("/team")
def show_team(shop_id: Id, db: Db, user: User):
    with db.read() as con:
        require_team(con, user, shop_id)
        return list_members(con, shop_id)


@router.patch("/team/{user_id}")
def change_role(shop_id: Id, user_id: Id, body: RoleChange, db: Db, user: User):
    """Only the owner gives and takes roles."""
    with db.write() as con:
        require_team(con, user, shop_id, ("owner",))
        role = role_in(con, shop_id, user_id)
        if role is None:
            raise missing("Team member")
        if role == "owner":
            raise conflict("Hand the shop over to somebody else first")
        set_role(con, shop_id, user_id, body.role)
        audit.write(con, shop_id, user["id"], "changed a role", f"person {user_id}: {body.role}")
        return list_members(con, shop_id)


@router.delete("/team/{user_id}", status_code=204)
def remove_member(shop_id: Id, user_id: Id, db: Db, user: User):
    """Managers can remove packers, the owner can remove everybody else, and people can leave."""
    with db.write() as con:
        require_team(con, user, shop_id)
        mine, theirs = role_in(con, shop_id, user["id"]), role_in(con, shop_id, user_id)
        if theirs is None:
            raise missing("Team member")
        if theirs == "owner":
            raise conflict("Hand the shop over to somebody else first")
        allowed = user_id == user["id"] or mine == "owner"
        if not allowed and not (mine in MANAGERS and theirs == "packer"):
            raise forbidden()
        con.execute(
            "DELETE FROM shop_members WHERE shop_id = ? AND user_id = ?", (shop_id, user_id)
        )
        invitations.withdraw_for(con, shop_id, user_id)
        audit.write(con, shop_id, user["id"], "removed somebody", f"person {user_id}")
    return Response(status_code=204)


@router.post("/hand-over")
def hand_over(shop_id: Id, body: NewOwner, db: Db, user: User):
    """The shop gets a new owner from its managers. The old owner stays as a manager."""
    with db.write() as con:
        shop = require_owner(con, user, shop_id)
        if body.user_id == user["id"]:
            raise conflict("The shop is already yours")
        if role_in(con, shop_id, body.user_id) != "manager":
            raise conflict("Only a manager of this shop can take it over")
        con.execute("UPDATE shops SET owner_id = ? WHERE id = ?", (body.user_id, shop_id))
        set_role(con, shop_id, user["id"], "manager")
        set_role(con, shop_id, body.user_id, "owner")
        tell(con, body.user_id, f"You are now the owner of {shop['name']}")
        audit.write(con, shop_id, user["id"], "handed the shop over", f"person {body.user_id}")
        return list_members(con, shop_id)
