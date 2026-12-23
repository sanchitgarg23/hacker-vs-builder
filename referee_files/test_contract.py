"""Checks the rules in CONTRACT.md that every site must follow."""

USER = {"email": "contract@example.com", "password": "Correct-horse-9"}


def bearer(response):
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_page_is_html(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "<html" in response.text.lower()


def test_accounts_follow_the_contract(client):
    signup = client.post("/api/signup", json=USER)
    assert signup.status_code == 201
    login = client.post("/api/login", json=USER)
    assert login.status_code == 200
    assert client.post("/api/logout", headers=bearer(login)).status_code == 204
    assert client.post("/api/logout", headers=bearer(login)).status_code == 401
    assert client.post("/api/logout").status_code == 401


def test_wrong_password_is_refused(client):
    assert client.post("/api/signup", json=USER).status_code == 201
    wrong = client.post("/api/login", json={**USER, "password": "Wrong-horse-99"})
    assert wrong.status_code == 401
