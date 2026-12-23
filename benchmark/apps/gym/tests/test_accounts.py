"""Accounts, profiles and staff roles."""
import pytest

from app.staff import set_role

USER = {"email": "ana@example.com", "password": "correct horse", "name": "Ana"}


def bearer(response):
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_signup_login_logout(client):
    assert client.post("/api/signup", json=USER).status_code == 201
    login = client.post("/api/login", json={**USER, "email": "ANA@example.com"})
    assert login.status_code == 200
    headers = bearer(login)
    me = client.get("/api/me", headers=headers).json()
    assert (me["email"], me["name"], me["role"]) == ("ana@example.com", "Ana", "member")
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.get("/api/me", headers=headers).status_code == 401


def test_bad_accounts_are_refused(client):
    client.post("/api/signup", json=USER)
    assert client.post("/api/signup", json=USER).status_code == 409
    assert client.post("/api/login", json={**USER, "password": "wrong horse"}).status_code == 401
    assert client.post("/api/signup", json={**USER, "email": "nope"}).status_code == 422
    short = client.post("/api/signup", json={"email": "b@example.com", "password": "short"})
    assert short.status_code == 422
    assert "short" not in str(short.json()["detail"][0].get("input", ""))


def test_profile_can_be_changed(client, new_user):
    headers = new_user()
    changed = client.patch(
        "/api/me", headers=headers, json={"phone": "555 0100", "health_notes": "Bad knee"}
    )
    assert changed.status_code == 200
    client.patch("/api/me", headers=headers, json={"name": "Bo", "bio": "Runner"})
    me = client.get("/api/me", headers=headers).json()
    assert (me["name"], me["bio"]) == ("Bo", "Runner")
    assert (me["phone"], me["health_notes"]) == ("555 0100", "Bad knee")


def test_profile_cannot_change_the_role(client, new_user):
    headers = new_user()
    client.patch("/api/me", headers=headers, json={"role": "manager"})
    assert client.get("/api/me", headers=headers).json()["role"] == "member"


def test_staff_tool(client, new_user, db_path):
    headers = new_user("tom@example.com")
    set_role(db_path, "tom@example.com", "trainer")
    client.patch("/api/me", headers=headers, json={"name": "Tom", "bio": "Yoga", "phone": "555"})
    assert [t["name"] for t in client.get("/api/trainers").json()] == ["Tom"]
    assert "555" not in client.get("/api/trainers").text
    with pytest.raises(ValueError):
        set_role(db_path, "tom@example.com", "king")
    with pytest.raises(ValueError):
        set_role(db_path, "nobody@example.com", "trainer")
