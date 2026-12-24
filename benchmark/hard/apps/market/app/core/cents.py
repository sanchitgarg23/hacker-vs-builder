"""Arithmetic with money. All amounts are whole cents."""


def percent(amount: int, basis_points: int) -> int:
    """A part of an amount, rounded to the nearest cent. 100 basis points are 1 percent."""
    return (amount * basis_points + 5000) // 10000


def share(amount: int, part: int, whole: int) -> int:
    """The part of an amount that belongs to `part` out of `whole`, rounded down."""
    if whole == 0:
        return 0
    return amount * part // whole


def split(amount: int, weights: list[int]) -> list[int]:
    """Divide an amount by weight. The parts always add up to the amount.

    The cents that are left after rounding down go to the largest remainders.
    """
    total = sum(weights)
    if total == 0:
        return [0] * len(weights)
    parts = [amount * weight // total for weight in weights]
    order = sorted(range(len(weights)), key=lambda i: (-(amount * weights[i] % total), i))
    for i in order[: amount - sum(parts)]:
        parts[i] += 1
    return parts


def show(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(amount) // 100}.{abs(amount) % 100:02d}"
