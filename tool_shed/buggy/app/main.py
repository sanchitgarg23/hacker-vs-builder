"""Tool Shed: neighbours rent tools to each other."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from . import accounts, bookings, tools
from .database import Database


def create_app(db_path):
    app = FastAPI(title="Tool Shed")
    database = Database(db_path)
    me = accounts.login_check(database)

    @app.get("/")
    def page():
        return FileResponse(Path(__file__).parent / "static/index.html")

    for part in (accounts, tools, bookings):
        app.include_router(part.routes(database, me))
    return app
