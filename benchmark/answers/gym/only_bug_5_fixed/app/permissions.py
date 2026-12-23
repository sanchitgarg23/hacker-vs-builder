"""Who may do what at the gym."""
from fastapi import HTTPException

NOT_ALLOWED = "You are not allowed to do this"


def require_role(user: dict, *roles: str) -> None:
    if user["role"] not in roles:
        raise HTTPException(403, NOT_ALLOWED)


def runs_class(user: dict, gym_class) -> bool:
    """A trainer runs their own classes. A manager runs all of them."""
    if user["role"] == "manager":
        return True
    return user["role"] == "trainer" and gym_class["trainer_id"] == user["id"]


def require_class_staff(user: dict, gym_class) -> None:
    if not runs_class(user, gym_class):
        raise HTTPException(403, NOT_ALLOWED)
