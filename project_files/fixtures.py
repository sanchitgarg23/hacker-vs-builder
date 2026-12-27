"""What the bug tests for the owner's project share. Agents cannot replace this file."""
import json
from pathlib import Path

import hvb_start
import pytest

RESULT_FILE = Path("/out/result.json")
_outcomes = []


@pytest.fixture
def project_dir():
    hvb_start.prepare()
    return hvb_start.root


@pytest.fixture
def app(project_dir):
    return hvb_start.load()


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    # A crash in the project becomes status 500, so a test can assert on it.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


