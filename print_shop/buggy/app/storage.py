"""Keeps the picture files in a folder next to the database, under names nobody can choose or guess."""
import secrets
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request


class Storage:
    def __init__(self, db_path):
        path = Path(db_path)
        self.folder = path.with_name(path.stem + "_pictures")
        self.folder.mkdir(exist_ok=True)

    def save(self, data: bytes) -> str:
        name = secrets.token_hex(16)
        self.path(name).write_bytes(data)
        return name

    def path(self, name: str) -> Path:
        return self.folder / name

    def delete(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


Files = Annotated[Storage, Depends(get_storage)]
