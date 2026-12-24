"""Things a person wants to remember. They hear about it when the price goes down."""
from fastapi import APIRouter, Response

from ..core import cents, clock
from ..core.db import Db
from ..core.errors import conflict, missing
from ..core.fields import Id
from ..people.accounts import User
from ..people.notifications import tell

MOST = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS wishes (
    user_id INTEGER NOT NULL REFERENCES users(id),
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    added_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, variant_id)
);
"""

router = APIRouter(prefix="/api/wishlist")

ON_SALE = (
    "products.status = 'active' AND variants.active = 1 "
    "AND shops.status = 'open' AND shops.suspended = 0"
)


def tell_about_lower_price(con, variant_id: int, price_cents: int) -> None:
    rows = con.execute(
        "SELECT wishes.user_id, products.title FROM wishes "
        "JOIN variants ON variants.id = variant_id "
        "JOIN products ON products.id = product_id JOIN shops ON shops.id = products.shop_id "
        f"WHERE variant_id = ? AND {ON_SALE}",
        (variant_id,),
    ).fetchall()
    for row in rows:
        tell(con, row["user_id"], f"{row['title']} now costs {cents.show(price_cents)}")


@router.get("")
def my_wishlist(db: Db, user: User):
    with db.read() as con:
        rows = con.execute(
            "SELECT variants.id, variants.name, variants.price_cents, products.id AS product_id, "
            f"products.title, ({ON_SALE}) AS on_sale FROM wishes "
            "JOIN variants ON variants.id = variant_id "
            "JOIN products ON products.id = product_id JOIN shops ON shops.id = products.shop_id "
            "WHERE wishes.user_id = ? ORDER BY added_at DESC, variants.id DESC",
            (user["id"],),
        ).fetchall()
    return [{**dict(row), "on_sale": bool(row["on_sale"])} for row in rows]


@router.put("/{variant_id}", status_code=204)
def add_wish(variant_id: Id, db: Db, user: User):
    with db.write() as con:
        row = con.execute(
            "SELECT 1 FROM variants JOIN products ON products.id = product_id "
            f"JOIN shops ON shops.id = products.shop_id WHERE variants.id = ? AND {ON_SALE}",
            (variant_id,),
        ).fetchone()
        if row is None:
            raise missing("Variant")
        count = con.execute(
            "SELECT COUNT(*) FROM wishes WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
        if count >= MOST:
            raise conflict(f"A wishlist can hold at most {MOST} things")
        con.execute(
            "INSERT OR IGNORE INTO wishes (user_id, variant_id, added_at) VALUES (?, ?, ?)",
            (user["id"], variant_id, clock.now()),
        )
    return Response(status_code=204)


@router.delete("/{variant_id}", status_code=204)
def remove_wish(variant_id: Id, db: Db, user: User):
    with db.write() as con:
        con.execute(
            "DELETE FROM wishes WHERE user_id = ? AND variant_id = ?", (user["id"], variant_id)
        )
    return Response(status_code=204)
