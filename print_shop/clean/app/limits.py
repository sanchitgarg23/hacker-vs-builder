"""Stops requests that are too large while they arrive, before anything is stored."""
from fastapi import HTTPException
from fastapi.responses import JSONResponse

NORMAL_BYTES = 256 * 1024
UPLOAD_BYTES = 5 * 1024 * 1024 + 64 * 1024  # the largest picture and the form around it
UPLOAD_PATH = "/api/pictures"
TOO_LARGE = "This is too large"


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = UPLOAD_BYTES if scope["path"] == UPLOAD_PATH else NORMAL_BYTES
        announced = dict(scope["headers"]).get(b"content-length", b"0")
        if not announced.isdigit() or int(announced) > limit:
            return await JSONResponse({"detail": TOO_LARGE}, 413)(scope, receive, send)
        arrived = 0

        async def counted():
            nonlocal arrived
            message = await receive()
            arrived += len(message.get("body", b""))
            if arrived > limit:
                raise HTTPException(413, TOO_LARGE)
            return message

        await self.app(scope, counted, send)
