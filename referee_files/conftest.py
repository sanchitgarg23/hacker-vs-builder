"""The referee's own fixtures and result recorder. Agents cannot replace this file."""
import json
from pathlib import Path

import pytest

RESULT_FILE = Path("/out/result.json")
_outcomes = []


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "site.db"


@pytest.fixture
def app(db_path):
    from app.main import create_app

    return create_app(str(db_path))


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    # A crash in the site becomes status 500, so a test can assert on it.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def new_user(client):
    count = 0

    def make(email=None, password="Correct-horse-9"):
        nonlocal count
        count += 1
        body = {"email": email or f"user{count}@example.com", "password": password}
        response = client.post("/api/signup", json=body)
        if response.status_code != 201:
            raise RuntimeError(f"signup returned {response.status_code}: {response.text[:300]}")
        return {"Authorization": "Bearer " + response.json()["token"]}

    return make


def _record(name, outcome, detail=""):
    _outcomes.append({"test": name, "outcome": outcome, "detail": str(detail)[-3000:]})


def pytest_collectreport(report):
    if report.failed:
        _record(report.nodeid, "invalid", report.longrepr)
    elif report.skipped:
        _record(report.nodeid, "invalid", "skipped")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.skipped or hasattr(report, "wasxfail"):
        _record(item.nodeid, "invalid", "skipped or marked as expected to fail")
    elif report.failed:
        asserted = call.when == "call" and call.excinfo.errisinstance(AssertionError)
        _record(item.nodeid, "fail" if asserted else "invalid", report.longrepr)
    elif call.when == "call":
        _record(item.nodeid, "pass")
    return report


def pytest_sessionfinish(session, exitstatus):
    RESULT_FILE.write_text(json.dumps(_outcomes))
