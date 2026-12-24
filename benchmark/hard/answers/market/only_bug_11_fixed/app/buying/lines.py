"""What the pieces of an order line are worth when they go back to the buyer or are cancelled."""
from ..core import cents


def gone(line) -> int:
    """Pieces that were cancelled or came back."""
    return line["cancelled"] + line["returned"]


def waiting(line) -> int:
    """Pieces that the shop still has to send."""
    return line["quantity"] - line["shipped"] - line["cancelled"]


def value(line, quantity: int) -> int:
    """What the buyer paid for the next pieces of this line that go back.

    Counting from the pieces that are already gone makes the values of all pieces add up to what
    was paid for the line.
    """
    before = gone(line)
    return cents.share(line["net_cents"], before + quantity, line["quantity"]) - cents.share(
        line["net_cents"], before, line["quantity"]
    )


def left(line) -> int:
    """What was paid for this line and not given back yet."""
    return line["net_cents"] - line["refunded_cents"]
