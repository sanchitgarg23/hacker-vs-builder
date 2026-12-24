"""The marketplace: puts the parts of the site together."""
import sqlite3
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from .aftersales import cases, disputes, goodwill, returns
from .buying import cancellations, cart, checkout, coupons, expiry, orders, shop_view, timeline
from .catalog import (
    browse, categories, importer, pages, products, questions, reviews, variants, wishlist,
)  # fmt: skip
from .core import audit, idempotency
from .core.db import Database, Db
from .delivery import shipments
from .money import cards, gift_cards, ledger, payments, payouts, points, refunds, wallet
from .people import accounts, addresses, notifications, profiles
from .people.permissions import admins_only, managers_only, support_only, team_only
from .reports import exports, invoices, platform, sales, saved_views, statements
from .shops import invitations, shipping_rates, shops, team, warehouses
from .stock import handling, levels, moves, reservations

PAGE = Path(__file__).parent / "static" / "index.html"

TABLES = (
    accounts, idempotency, profiles, addresses, notifications, shops, audit, invitations,
    warehouses, shipping_rates, products, variants, wishlist, reviews, questions, levels, moves,
    cart, orders, reservations, timeline, coupons, ledger, cards, points, wallet, gift_cards,
    refunds, payouts, shipments, returns, disputes, saved_views, exports,
)  # fmt: skip
SCHEMA = "\n".join(module.SCHEMA for module in TABLES)

# These check for themselves who sends the request.
OPEN = (
    accounts.router, profiles.router, addresses.router, notifications.router, categories.router,
    browse.router, pages.router, reviews.router, questions.router, wishlist.router, shops.router,
    team.router, invitations.router, shipping_rates.public_router, cart.router, checkout.router,
    orders.router, cancellations.buyer_router, payments.router, refunds.router, points.router,
    wallet.router, gift_cards.router, payouts.bank_router, payouts.router, shipments.buyer_router,
    returns.buyer_router, disputes.router, exports.link_router, statements.shop_router,
    statements.buyer_router, invoices.buyer_router,
)  # fmt: skip
FOR_TEAM = (
    warehouses.team_router, levels.router, moves.router, handling.router, shop_view.router,
    shipments.shop_router, returns.shop_router, saved_views.router, invoices.shop_router,
)  # fmt: skip
FOR_MANAGERS = (
    audit.router, products.router, variants.router, importer.router, warehouses.router,
    shipping_rates.team_router, coupons.shop_router, cancellations.shop_router, goodwill.router,
    sales.router, exports.router,
)  # fmt: skip
FOR_ADMINS = (coupons.market_router, platform.router)
FOR_SUPPORT = (cases.router,)


def up_to_date(db: Db) -> None:
    """Before every request: do what became due by time alone, so that everybody sees the truth."""
    expiry.tidy(db)
    shipments.settle_old(db)
    idempotency.tidy(db)


def invalid_request(request: Request, error: RequestValidationError):
    problems = [
        {"field": ".".join(str(p) for p in item["loc"][1:]), "message": item["msg"]}
        for item in error.errors()
    ]
    return JSONResponse({"detail": problems}, status_code=422)


def broken_rule(request: Request, error: sqlite3.IntegrityError):
    """The database refused a change that breaks one of its rules. Nothing was stored."""
    return JSONResponse({"detail": "This is not possible right now"}, status_code=409)


def create_app(db_path) -> FastAPI:
    # The built-in documentation pages run scripts from another website, so they are off.
    app = FastAPI(title="Market", docs_url=None, redoc_url=None)
    app.state.database = Database(db_path, SCHEMA)
    groups = (
        (OPEN, []),
        (FOR_TEAM, [Depends(team_only)]),
        (FOR_MANAGERS, [Depends(managers_only)]),
        (FOR_ADMINS, [Depends(admins_only)]),
        (FOR_SUPPORT, [Depends(support_only)]),
    )
    for routers, checks in groups:
        for router in routers:
            app.include_router(router, dependencies=[Depends(up_to_date), *checks])
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.add_exception_handler(sqlite3.IntegrityError, broken_rule)

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    return app
