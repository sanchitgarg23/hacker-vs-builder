"""Remembers answers, so that a repeated request gets the first answer and does no work.

A client sends the header `Idempotency-Key` with a value of its own for each new action. If the
connection breaks, it sends the same request with the same key again.
"""
import hashlib
import json
from typing import Annotated

from fastapi import Header
from pydantic import BaseModel

from . import clock
from .errors import conflict

KEEP = 7 * clock.DAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS answers (
    user_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    key TEXT NOT NULL,
    body_hash TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, action, key)
);
CREATE INDEX IF NOT EXISTS answers_by_age ON answers (created_at);
"""

Key = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=1, max_length=100)
]


def tidy(db) -> None:
    """Forget answers that are too old to be used. They can hold secrets, like gift card codes."""
    oldest = clock.now() - KEEP
    with db.read() as con:
        found = con.execute(
            "SELECT 1 FROM answers WHERE created_at <= ? LIMIT 1", (oldest,)
        ).fetchone()
    if found:
        with db.write() as con:
            con.execute("DELETE FROM answers WHERE created_at <= ?", (oldest,))


def _hash(body: BaseModel | None) -> str:
    content = "" if body is None else body.model_dump_json()
    return hashlib.sha256(content.encode()).hexdigest()


def earlier(con, user_id: int, action: str, key: str | None, body: BaseModel | None):
    """The answer to the same request, if it was done before."""
    if key is None:
        return None
    row = con.execute(
        "SELECT body_hash, answer FROM answers "
        "WHERE user_id = ? AND action = ? AND key = ? AND created_at > ?",
        (user_id, action, key, clock.now() - KEEP),
    ).fetchone()
    if row is None:
        return None
    if row["body_hash"] != _hash(body):
        raise conflict("This Idempotency-Key was used for a different request")
    return json.loads(row["answer"])


def remember(
    con, user_id: int, action: str, key: str | None, body: BaseModel | None, answer: dict
) -> dict:
    """Keep the answer in the same transaction as the work itself."""
    if key is not None:
        con.execute(
            "INSERT OR REPLACE INTO answers (user_id, action, key, body_hash, answer, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, action, key, _hash(body), json.dumps(answer), clock.now()),
        )
    return answer
