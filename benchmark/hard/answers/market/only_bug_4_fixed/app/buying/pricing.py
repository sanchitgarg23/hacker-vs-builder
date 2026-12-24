"""Works out what a cart costs: goods, discounts and shipping, for each shop and together."""
from itertools import groupby

from ..shops import shipping_rates
from . import coupons


def shop_part(con, shop_id: int, items: list[dict], country: str) -> dict:
    goods = sum(item["seen_cents"] * item["quantity"] for item in items)
    discount = sum(item["discount_cents"] for item in items)
    grams = sum(item["grams"] * item["quantity"] for item in items)
    shipping = shipping_rates.cost(con, shop_id, country, grams, goods - discount)
    return {
        "shop_id": shop_id,
        "shop_name": items[0]["shop_name"],
        "items": items,
        "items_cents": goods,
        "discount_cents": discount,
        "shipping_cents": shipping,
        "total_cents": goods - discount + shipping,
    }


def quote(con, user_id: int, items: list[dict], country: str, code: str | None) -> dict:
    """The price of an order for this buyer, with one part for each shop."""
    coupon = coupons.find_usable(con, code, user_id) if code else None
    discounts = coupons.discounts(coupon, items) if coupon else [0] * len(items)
    items = [{**item, "discount_cents": cut} for item, cut in zip(items, discounts)]
    items.sort(key=lambda item: item["shop_id"])
    parts = [
        shop_part(con, shop_id, list(group), country)
        for shop_id, group in groupby(items, key=lambda item: item["shop_id"])
    ]
    sums = {
        key: sum(part[key] for part in parts)
        for key in ("items_cents", "discount_cents", "shipping_cents", "total_cents")
    }
    return {"parts": parts, "coupon_id": coupon["id"] if coupon else None, **sums}
