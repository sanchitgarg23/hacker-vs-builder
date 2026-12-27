"""Added to the referee's conftest.py for a replay. Writes down what the test really does to the site."""
import json as _json
import sqlite3 as _sqlite3
import sys as _sys
import threading as _threading

from starlette.testclient import TestClient as _TestClient

_steps, _step_lock = [], _threading.Lock()
_real_send, _real_connect = _TestClient.send, _sqlite3.connect


def _readable(raw):
    text = raw.decode("utf-8", "replace")
    try:
        return _json.loads(text)
    except ValueError:
        return text[:2000]


def _send(self, request, **more):
    answer = _real_send(self, request, **more)
    try:
        sent = _readable(request.read()) if "multipart" not in request.headers.get("content-type", "") else "(a file)"
        got = _readable(answer.read())
    except Exception:
        sent, got = "", ""
    together = _threading.current_thread().name.partition("same-moment-")[2]
    with _step_lock:
        _steps.append({"kind": "request", "together": int(together) if together.isdigit() else None, "method": request.method, "path": request.url.raw_path.decode("ascii", "replace"),
                       "login": request.headers.get("authorization", ""), "sent": sent, "status": answer.status_code, "got": got})
    return answer


def _connect(*args, **more):
    con = _real_connect(*args, **more)
    caller = _sys._getframe(1)
    if caller.f_code.co_name == "_hvb_connect":  # part of the fixture at_the_same_moment, which every connection goes through
        caller = caller.f_back
    if caller.f_code.co_filename.endswith("test_file.py"):  # the test itself, not the site

        def note(statement):
            if statement.split(None, 1)[0].upper() in ("INSERT", "UPDATE", "DELETE", "REPLACE"):
                with _step_lock:
                    _steps.append({"kind": "database", "statement": statement[:500]})

        con.set_trace_callback(note)
    return con


_TestClient.send = _send
_sqlite3.connect = _connect


def _in_order(steps):
    """Answers to requests of the same moment arrive in any order. Put them in the order of the test."""
    ordered, group = [], []
    for step in [*steps, {}]:
        if step.get("together") is not None:
            group.append(step)
            continue
        ordered += sorted(group, key=lambda one: one["together"]) + [step]
        group = []
    return ordered[:-1]


def pytest_unconfigure(config):
    with open("/out/steps.json", "w") as file:
        _json.dump(_in_order(_steps)[:300], file)
