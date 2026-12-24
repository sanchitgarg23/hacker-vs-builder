"""Who may do what in the print shop."""
from fastapi import HTTPException


def is_staff(user: dict) -> bool:
    return user["role"] == "staff"


def require_staff(user: dict) -> None:
    if not is_staff(user):
        raise HTTPException(403, "You are not allowed to do this")
