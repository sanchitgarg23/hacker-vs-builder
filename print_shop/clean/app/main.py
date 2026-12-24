"""Inkwell Prints: puts the parts of the site together."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from . import accounts, bank, cards, catalog, codes, orders, payments, pictures, receipts, refunds, repeats
from .db import Database
from .limits import BodyLimit
from .storage import Storage

PAGE = Path(__file__).parent / "static" / "index.html"
PARTS = (accounts, pictures, catalog, codes, bank, cards, orders, payments, refunds, receipts, repeats)
SCHEMA = "\n".join(part.SCHEMA for part in PARTS if hasattr(part, "SCHEMA"))


def create_app(db_path) -> FastAPI:
    # The built-in documentation pages run scripts from another website, so they are off.
    app = FastAPI(title="Inkwell Prints", docs_url=None, redoc_url=None)
    app.state.database = Database(db_path, SCHEMA)
    app.state.storage = Storage(db_path)
    app.add_middleware(BodyLimit)
    for part in PARTS:
        if hasattr(part, "router"):
            app.include_router(part.router)

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, error: RequestValidationError):
        problems = [
            {"field": ".".join(str(p) for p in item["loc"][1:]), "message": item["msg"]}
            for item in error.errors()
        ]
        return JSONResponse({"detail": problems}, status_code=422)

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    @app.get("/api/me")
    def me(user: accounts.User):
        return {key: user[key] for key in ("id", "email", "name", "role")}

    return app
