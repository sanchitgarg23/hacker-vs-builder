"""Works out what an order costs. The only place with these rules."""
from . import catalog, codes, pictures

SHIPPING_CENTS = 490
FREE_SHIPPING_FROM = 4000
MANY_COPIES = ((100, 20), (25, 10))  # from this many copies, this many percent off


def copies_discount(copies: int) -> int:
    return next((percent for least, percent in MANY_COPIES if copies >= least), 0)


def price_line(con, line, user: dict) -> dict:
    picture = pictures.find_own(con, line.picture_id, user)
    size = catalog.find_size(con, line.size)
    catalog.require_enough_pixels(picture, size)
    unit = size["price_cents"] + catalog.PAPERS[line.paper]
    full = unit * line.copies
    return {
        "picture_id": picture["id"],
        "picture_name": picture["name"],
        "size": size["code"],
        "paper": line.paper,
        "copies": line.copies,
        "unit_cents": unit,
        "total_cents": full - full * copies_discount(line.copies) // 100,
    }


def price_order(con, lines, code_text: str | None, user: dict, order_id: int | None = None) -> dict:
    priced = [price_line(con, line, user) for line in lines]
    prints = sum(line["total_cents"] for line in priced)
    code = codes.find_usable(con, code_text, user["id"], order_id, prints) if code_text else None
    discount = codes.discount(code, prints) if code else 0
    shipping = 0 if prints - discount >= FREE_SHIPPING_FROM else SHIPPING_CENTS
    return {
        "lines": priced,
        "code_id": code["id"] if code else None,
        "prints_cents": prints,
        "discount_cents": discount,
        "shipping_cents": shipping,
        "total_cents": prints - discount + shipping,
    }
