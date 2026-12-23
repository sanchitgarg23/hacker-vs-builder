"""Who may do what. Customers, restaurants and couriers have different roles."""
from fastapi import HTTPException

NOT_ALLOWED = "You are not allowed to do this"


def require_role(user: dict, role: str) -> None:
    if user["role"] != role:
        raise HTTPException(403, NOT_ALLOWED)


def require_owner(user: dict, restaurant) -> None:
    """Only the person who runs this restaurant."""
    if user["role"] != "restaurant" or restaurant["owner_id"] != user["id"]:
        raise HTTPException(403, NOT_ALLOWED)
