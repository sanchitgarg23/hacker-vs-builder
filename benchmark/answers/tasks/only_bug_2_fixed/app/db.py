"""SQLite access. Every request opens its own short transaction."""
import sqlite3
from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends, Request


class Database:
    def __init__(self, path: str, schema: str):
        self.path = str(path)
        con = sqlite3.connect(self.path)
        try:
            con.executescript(schema)
        finally:
            con.close()

    @contextmanager
    def _transaction(self, begin: str):
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.create_function("contains", 2, contains, deterministic=True)
        con.execute("PRAGMA foreign_keys = ON")
        try:
            con.execute(begin)
            yield con
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def read(self):
        return self._transaction("BEGIN")

    def write(self):
        return self._transaction("BEGIN IMMEDIATE")


def get_database(request: Request) -> Database:
    return request.app.state.database


Db = Annotated[Database, Depends(get_database)]


def contains(text: str, part: str) -> bool:
    """SQL function: finds the part anywhere and ignores case in all alphabets, unlike LIKE."""
    return part.casefold() in text.casefold()
