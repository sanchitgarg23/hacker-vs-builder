"""Divides a refund over the ways in which the order was paid."""
from ..core import cents


def divide(order, amount: int) -> dict[str, int]:
    """The next part of the refunds of an order, for points, wallet and card.

    Every way gets the same share back that it paid, and the card gets the rest.
    """
    total = order["total_cents"]
    to_points = cents.share(order["points_cents"], amount, total)
    to_wallet = cents.share(order["wallet_cents"], amount, total)
    return {"points": to_points, "wallet": to_wallet, "card": amount - to_points - to_wallet}
