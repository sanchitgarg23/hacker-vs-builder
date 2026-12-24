"""Remembers the answers to requests with an Idempotency-Key, so that a repeated one does nothing twice."""
import json
from typing import Annotated

from fastapi import Header, HTTPException
from pydantic import StringConstraints

SCHEMA = """
CREATE TABLE IF NOT EXISTS answers (
    user_id INTEGER NOT NULL REFERENCES users(id),
    key TEXT NOT NULL,
    request TEXT NOT NULL,
    status INTEGER NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);
"""

Key = Annotated[
    Annotated[str, StringConstraints(min_length=1, max_length=100)] | None, Header(alias="Idempotency-Key")
]


def earlier_answer(con, user: dict, key: str | None, request: dict) -> tuple[int, dict] | None:
    if key is None:
        return None
    row = con.execute("SELECT * FROM answers WHERE user_id = ? AND key = ?", (user["id"], key)).fetchone()
    if row is None:
        return None
    if json.loads(row["request"]) != request:
        raise HTTPException(409, "This Idempotency-Key belongs to another request")
    return row["status"], json.loads(row["body"])


def remember(con, user: dict, key: str | None, request: dict, status: int, body: dict) -> None:
    if key is not None:
        con.execute(
            "INSERT INTO answers VALUES (?, ?, ?, ?, ?)",
            (user["id"], key, json.dumps(request), status, json.dumps(body)),
        )
