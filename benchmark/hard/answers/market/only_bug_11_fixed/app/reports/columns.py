"""The columns of the stock list, and how a person can sort by them."""
from ..core.errors import wrong_input

COLUMNS = ("sku", "title", "variant", "price_cents", "on_hand", "reserved", "available")


def check_sort(sort: str) -> str:
    """Columns with commas between them, each with "desc" behind it if the order is reversed."""
    parts = []
    for part in sort.split(","):
        words = part.split()
        if not words or words[0] not in COLUMNS or words[1:] not in ([], ["desc"]):
            raise wrong_input(f"Sort by some of these columns: {', '.join(COLUMNS)}")
        parts.append(" ".join(words))
    return ", ".join(parts)
