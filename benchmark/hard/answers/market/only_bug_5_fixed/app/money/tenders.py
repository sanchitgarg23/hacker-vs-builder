"""Divides a refund over the ways in which the order was paid."""
from ..core import cents


def divide(order, amount: int) -> dict[str, int]:
    """The next part of the refunds of an order, for points, wallet and card.

    Every way gets the same share back that it paid. The numbers are counted from the refunds that
    were made before, so the cents add up when an order is paid back in several steps.
    """
    total, before = order["total_cents"], order["refunded_cents"]
    kept_here = order["points_cents"] + order["wallet_cents"]
    old = cents.share(kept_here, before, total)
    new = cents.share(kept_here, before + amount, total)
    to_points = cents.share(order["points_cents"], new, kept_here) - cents.share(
        order["points_cents"], old, kept_here
    )
    return {"points": to_points, "wallet": new - old - to_points, "card": amount - (new - old)}
