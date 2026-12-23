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
        # LIKE ignores case only for ASCII letters, so searches compare casefolded text.
        con.create_function("casefold", 1, str.casefold, deterministic=True)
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


def like(text: str) -> str:
    """A LIKE pattern that finds the text anywhere, in any case.

    Use it as: casefold(column) LIKE ? ESCAPE '!'
    """
    text = text.casefold()
    for special in "!%_":
        text = text.replace(special, "!" + special)
    return f"%{text}%"
