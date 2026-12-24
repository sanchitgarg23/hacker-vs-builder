"""The fixed list of categories."""
from typing import Literal

from fastapi import APIRouter

Category = Literal["home", "garden", "kitchen", "clothes", "books", "toys", "sport", "other"]
NAMES = {
    "home": "Home",
    "garden": "Garden",
    "kitchen": "Kitchen",
    "clothes": "Clothes",
    "books": "Books",
    "toys": "Toys",
    "sport": "Sport",
    "other": "Everything else",
}

router = APIRouter(prefix="/api/categories")


@router.get("")
def list_categories():
    return [{"id": key, "name": name} for key, name in NAMES.items()]
