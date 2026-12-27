import pytest


def test_login(client, login):
    assert client.get("/me", headers=login("a@example.com")).json()["email"] == "a@example.com"
    assert client.get("/me").status_code == 401


def test_only_staff_adds_books(client, login):
    assert client.post("/books", json={"title": "Dune", "copies": 1}, headers=login("a@example.com")).status_code == 403


@pytest.mark.skip(reason="needs the mail server")
def test_mail():
    pass
