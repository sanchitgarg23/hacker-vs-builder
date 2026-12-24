"""Invoices for printing. Each shop writes its own invoice for its part of an order."""
import json
from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from ..buying import orders
from ..core import clock
from ..core.cents import show
from ..core.db import Db
from ..core.errors import conflict
from ..core.fields import Id
from ..people.accounts import User

buyer_router = APIRouter(prefix="/api/parts/{part_id}/invoice")
shop_router = APIRouter(prefix="/api/shops/{shop_id}/orders/{part_id}/invoice")

STYLE = "body{font-family:system-ui;margin:2rem}td,th{padding:.2rem 1rem;text-align:left}"


def invoice_html(con, part) -> str:
    order = orders.find(con, part["order_id"])
    if order["paid_at"] is None:
        raise conflict("There is no invoice before the order is paid")
    shop = con.execute("SELECT name FROM shops WHERE id = ?", (part["shop_id"],)).fetchone()
    address = json.loads(order["address"])
    place = "<br>".join(
        escape(address[key]) for key in ("name", "street", "postcode", "city", "country")
    )
    rows = "".join(
        f"<tr><td>{escape(line['title'])}, {escape(line['variant_name'])}</td>"
        f"<td>{line['quantity']}</td><td>{show(line['unit_cents'])}</td>"
        f"<td>{show(line['net_cents'])}</td></tr>"
        for line in orders.lines_of(con, part["id"])
    )
    refunded = (
        f"<p>Paid back: {show(part['refunded_cents'])}</p>" if part["refunded_cents"] else ""
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>Invoice {part['id']}</title><style>{STYLE}</style></head><body>"
        f"<h1>Invoice {part['id']}</h1><p>{escape(shop['name'])}<br>"
        f"{clock.iso(order['paid_at'])[:10]}</p><p>{place}</p>"
        f"<table><tr><th>Goods</th><th>Pieces</th><th>Each</th><th>Sum</th></tr>{rows}</table>"
        f"<p>Discount: {show(part['discount_cents'])}</p>"
        f"<p>Shipping: {show(part['shipping_cents'])}</p>"
        f"<p><strong>Total: {show(part['total_cents'])}</strong></p>{refunded}</body></html>"
    )


@buyer_router.get("", response_class=HTMLResponse)
def my_invoice(part_id: Id, db: Db, user: User):
    with db.read() as con:
        return invoice_html(con, orders.find_own_part(con, part_id, user["id"]))


@shop_router.get("", response_class=HTMLResponse)
def shop_invoice(shop_id: Id, part_id: Id, db: Db):
    with db.read() as con:
        return invoice_html(con, orders.find_shop_part(con, part_id, shop_id))
