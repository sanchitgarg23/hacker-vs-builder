# ---- Added by Hacker vs Builder: the fixture at_the_same_moment. SAME_MOMENT.md explains it. ----
import asyncio as _asyncio
import contextvars as _contextvars
import re as _re
import sqlite3 as _sqlite3
import threading as _threading

import pytest as _pytest
from starlette.applications import Starlette as _Starlette
from starlette.testclient import TestClient as _TestClient

_PATIENCE = 1.5  # seconds that a request waits for the others before it goes on alone
_CHANGES = _re.compile(r"\s*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*(?:INSERT|UPDATE|DELETE|REPLACE|WITH\b.*\b(?:INSERT|UPDATE|DELETE|REPLACE))\b", _re.I | _re.S)
_mine = _contextvars.ContextVar("hvb_moment", default=None)  # in the site: which request this code belongs to
_sender = _threading.local()  # in the test: which of the functions is running
_moments = {}
_MARK = "x-hvb-moment"


class _Moment:
    """Holds every request just before it changes data, until the others are as far. That is the worst honest timing."""

    def __init__(self, count):
        self.at, self.over, self.one_by_one = [0] * count, [False] * count, False
        self.news = _threading.Condition()

    def arrive(self, who):
        with self.news:
            self.at[who] += 1
            step = self.at[who]
            self.news.notify_all()
            if self.one_by_one:
                return
            others = [n for n in range(len(self.at)) if n != who]
            if not self.news.wait_for(lambda: self.one_by_one or all(self.over[n] or self.at[n] >= step for n in others), _PATIENCE):
                self.one_by_one = True  # the site lets only one in at a time, which is a correct way to do it
                self.news.notify_all()

    def leave(self, who):
        with self.news:
            self.over[who] = True
            self.news.notify_all()


def _before(statement):
    mine = _mine.get()
    if mine and isinstance(statement, str) and _CHANGES.match(statement):
        try:
            _asyncio.get_running_loop()
        except RuntimeError:
            mine[0].arrive(mine[1])
        # Code on the event loop cannot be interrupted here, so it does not wait.


class _Cursor(_sqlite3.Cursor):
    def execute(self, statement, *values):
        _before(statement)
        return super().execute(statement, *values)

    def executemany(self, statement, *values):
        _before(statement)
        return super().executemany(statement, *values)


class _Connection(_sqlite3.Connection):
    def cursor(self, factory=_Cursor):
        return super().cursor(factory)

    def execute(self, statement, *values):  # Python's own version would not use the cursor above
        return self.cursor().execute(statement, *values)

    def executemany(self, statement, *values):
        return self.cursor().executemany(statement, *values)


_send_before, _call_before, _connect_before = _TestClient.send, _Starlette.__call__, _sqlite3.connect


def _hvb_send(self, request, **more):
    if getattr(_sender, "mark", None):
        request.headers[_MARK] = _sender.mark
    return _send_before(self, request, **more)


async def _hvb_call(self, scope, receive, send):
    """Tells the site's code which request it works for, and hides the mark from the site."""
    marks = [value.decode() for name, value in scope.get("headers", ()) if name == _MARK.encode()]
    if marks and marks[0] in _moments:
        scope = {**scope, "headers": [pair for pair in scope["headers"] if pair[0] != _MARK.encode()]}
        _mine.set(_moments[marks[0]])
    await _call_before(self, scope, receive, send)


def _hvb_connect(*args, **more):
    if len(args) < 6:
        more.setdefault("factory", _Connection)
    return _connect_before(*args, **more)


_sqlite3.connect = _sqlite3.dbapi2.connect = _hvb_connect
_TestClient.send, _Starlette.__call__ = _hvb_send, _hvb_call


@_pytest.fixture
def at_the_same_moment():
    def run(*calls):
        if not 2 <= len(calls) <= 5:
            raise RuntimeError("at_the_same_moment takes 2 to 5 functions")
        moment, start = _Moment(len(calls)), _threading.Barrier(len(calls))
        answers, problems = [None] * len(calls), []

        def one(number, call):
            _sender.mark = f"{id(moment)}-{number}"
            _moments[_sender.mark] = (moment, number)
            try:
                start.wait(10)
                answers[number] = call()
            except BaseException as problem:
                problems.append(problem)
            finally:
                moment.leave(number)

        threads = [_threading.Thread(target=one, args=pair, name=f"same-moment-{pair[0]}", daemon=True) for pair in enumerate(calls)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(40)
        if problems or any(thread.is_alive() for thread in threads):
            raise RuntimeError(f"The requests could not be sent at the same moment: {problems or 'no answer in time'}")
        return answers

    return run
