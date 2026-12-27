import os

import pytest

os.environ["STAFF_EMAIL"] = "staff@example.com"


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from library.db import Base, engine
    from library.main import app

    Base.metadata.drop_all(engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def login(client):
    def make(email):
        body = {"email": email, "password": "a-long-password"}
        client.post("/register", json=body)
        return {"Authorization": "Bearer " + client.post("/login", json=body).json()["token"]}

    return make
