from contextlib import asynccontextmanager

from fastapi import FastAPI

from .db import Base, engine
from .routers import books, loans, members


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Library", lifespan=lifespan)
for part in (members, books, loans):
    app.include_router(part.router)
