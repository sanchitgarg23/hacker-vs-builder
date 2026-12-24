"""Signup, login and logout."""

USER = {"email": "ana@example.com", "password": "correct horse"}


def bearer(response):
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_signup_then_login(client):
    signup = client.post("/api/signup", json=USER)
    assert signup.status_code == 201
    assert client.get("/api/orders", headers=bearer(signup)).status_code == 200
    login = client.post("/api/login", json=USER)
    assert login.status_code == 200
    assert client.get("/api/orders", headers=bearer(login)).status_code == 200


def test_wrong_password_is_refused(client):
    client.post("/api/signup", json=USER)
    response = client.post("/api/login", json={**USER, "password": "wrong horse"})
    assert response.status_code == 401


def test_same_email_cannot_sign_up_twice(client):
    client.post("/api/signup", json=USER)
    assert client.post("/api/signup", json=USER).status_code == 409


def test_bad_signup_is_refused(client):
    assert client.post("/api/signup", json={"email": "nope", "password": "long enough"}).status_code == 422
    assert client.post("/api/signup", json={"email": "a@example.com", "password": "short"}).status_code == 422


def test_logout_ends_the_session(client):
    headers = bearer(client.post("/api/signup", json=USER))
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.get("/api/orders", headers=headers).status_code == 401
