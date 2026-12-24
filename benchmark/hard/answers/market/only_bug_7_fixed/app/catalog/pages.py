"""A plain page for one product, for sharing its address. It works without JavaScript."""
from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from ..core import cents
from ..core.db import Db
from ..core.errors import missing
from ..core.fields import Id

router = APIRouter()

STYLE = "body{font-family:system-ui;max-width:40rem;margin:2rem auto;padding:0 1rem}"


@router.get("/p/{product_id}", response_class=HTMLResponse)
def product_page(product_id: Id, db: Db):
    with db.read() as con:
        product = con.execute(
            "SELECT products.*, shops.name AS shop_name FROM products "
            "JOIN shops ON shops.id = products.shop_id WHERE products.id = ? "
            "AND products.status = 'active' AND shops.status = 'open' AND shops.suspended = 0",
            (product_id,),
        ).fetchone()
        if product is None:
            raise missing("Product")
        variants = con.execute(
            "SELECT name, price_cents FROM variants WHERE product_id = ? AND active = 1 ORDER BY id",
            (product_id,),
        ).fetchall()
    title = escape(product["title"])
    prices = "".join(
        f"<li>{escape(row['name'])}: {cents.show(row['price_cents'])}</li>" for row in variants
    )
    return (
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{title}</title>"
        f"<style>{STYLE}</style></head><body><h1>{title}</h1>"
        f"<p>Sold by {escape(product['shop_name'])}</p>{product['description_html']}"
        f"<ul>{prices}</ul><p><a href='/'>Go to the market</a></p></body></html>"
    )
