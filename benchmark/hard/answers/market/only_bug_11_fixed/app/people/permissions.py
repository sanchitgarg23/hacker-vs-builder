"""Who may do what.

Members buy and can open shops. Every shop has a team with an owner, managers and packers.
Support staff work on cases, admins run the marketplace.
"""
from ..core.db import Db
from ..core.errors import forbidden, missing
from ..core.fields import Id
from .accounts import User

MANAGERS = ("owner", "manager")
TEAM = ("owner", "manager", "packer")


def require_role(user: dict, *roles: str) -> None:
    if user["role"] not in roles:
        raise forbidden()


def role_in(con, shop_id: int, user_id: int) -> str | None:
    """The role of a person in the team of a shop, or None."""
    row = con.execute(
        "SELECT role FROM shop_members WHERE shop_id = ? AND user_id = ?", (shop_id, user_id)
    ).fetchone()
    return row["role"] if row else None


def find_shop(con, shop_id: int):
    shop = con.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
    if shop is None:
        raise missing("Shop")
    return shop


def require_team(con, user: dict, shop_id: int, roles=TEAM):
    """The shop, if the person is in its team with one of these roles."""
    shop = find_shop(con, shop_id)
    if role_in(con, shop_id, user["id"]) not in roles:
        raise forbidden()
    return shop


def require_owner(con, user: dict, shop_id: int):
    """The shop, if it belongs to this person. For everything about the shop's own money."""
    shop = find_shop(con, shop_id)
    if shop["owner_id"] != user["id"]:
        raise forbidden()
    return shop


def has_part_in(con, user_id: int, shop_order) -> bool:
    """Is this the buyer, or somebody from the shop?"""
    return (
        shop_order["buyer_id"] == user_id
        or role_in(con, shop_order["shop_id"], user_id) is not None
    )


def require_neutral(con, user_id: int, shop_order) -> None:
    if has_part_in(con, user_id, shop_order):
        raise forbidden("This case is about you or your shop")


# For whole groups of requests below /api/shops/{shop_id}, see main.py.


def team_only(shop_id: Id, db: Db, user: User) -> None:
    with db.read() as con:
        require_team(con, user, shop_id)


def managers_only(shop_id: Id, db: Db, user: User) -> None:
    with db.read() as con:
        require_team(con, user, shop_id, MANAGERS)


def admins_only(user: User) -> None:
    require_role(user, "admin")


def support_only(user: User) -> None:
    require_role(user, "support")
