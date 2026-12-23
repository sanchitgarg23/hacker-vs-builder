"""Accounts, restaurants, menus and coupons."""
import calendar

import pytest

from app.staff import set_role

PLACE = {"name": "Luigi", "opens": "00:00", "closes": "00:00"}


@pytest.fixture
def owner(new_user, db_path):
    def make(email="luigi@example.com"):
        headers = new_user(email)
        set_role(db_path, email, "restaurant")
        return headers

    return make


def add(client, headers, **more):
    return client.post("/api/restaurants", headers=headers, json={**PLACE, **more})


def dish(client, headers, restaurant_id, name="Pizza", price=1200):
    url = f"/api/restaurants/{restaurant_id}/menu"
    return client.post(url, headers=headers, json={"name": name, "price_cents": price})


def test_accounts(client):
    user = {"email": "ana@example.com", "password": "correct horse"}
    assert client.post("/api/signup", json=user).status_code == 201
    assert client.post("/api/signup", json=user).status_code == 409
    login = client.post("/api/login", json=user)
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    assert client.get("/api/orders", headers=headers).json() == []
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.get("/api/orders", headers=headers).status_code == 401
    assert client.post("/api/login", json={**user, "password": "wrong horse"}).status_code == 401


def test_page_is_served(client):
    assert "Quick Bites" in client.get("/").text


def test_restaurant_accounts_add_restaurants(client, owner, new_user):
    luigi = owner()
    added = add(client, luigi, delivery_fee_cents=250)
    assert added.status_code == 201
    assert (added.json()["open_now"], added.json()["rating"]) == (True, None)
    assert add(client, new_user()).status_code == 403
    assert add(client, luigi, opens="25:00").status_code == 422
    assert add(client, luigi, name=" ").status_code == 422
    assert [r["name"] for r in client.get("/api/my/restaurants", headers=luigi).json()] == ["Luigi"]


def test_list_search_and_sort(client, owner):
    luigi = owner()
    add(client, luigi, name="Burger Bar", delivery_fee_cents=300)
    add(client, luigi, name="anna's Pizza", delivery_fee_cents=100, description="100% cheese")
    names = lambda query: [r["name"] for r in client.get("/api/restaurants" + query).json()]
    assert names("") == ["anna's Pizza", "Burger Bar"]
    assert names("?sort=newest") == ["anna's Pizza", "Burger Bar"]
    assert names("?sort=delivery_fee") == ["anna's Pizza", "Burger Bar"]
    assert names("?q=burger") == ["Burger Bar"]
    assert names("?q=100%25") == ["anna's Pizza"]
    assert client.get("/api/restaurants?sort=owner_id").status_code == 422


def test_opening_hours(client, owner, monkeypatch):
    add(client, owner(), opens="09:00", closes="17:00")
    today = calendar.timegm((2026, 5, 4, 0, 0, 0))
    for hour, expected in ((8, False), (9, True), (16, True), (17, False)):
        monkeypatch.setattr("app.clock.now", lambda hour=hour: today + hour * 3600)
        assert client.get("/api/restaurants/1").json()["open_now"] is expected
        assert len(client.get("/api/restaurants?open_now=true").json()) == int(expected)


def test_change_and_pause(client, owner):
    luigi, mario = owner(), owner("mario@example.com")
    url = f"/api/restaurants/{add(client, luigi).json()['id']}"
    assert client.patch(url, headers=mario, json={"name": "Mario"}).status_code == 403
    changed = client.patch(url, headers=luigi, json={"paused": True, "description": "Back soon"})
    assert (changed.json()["open_now"], changed.json()["name"]) == (False, "Luigi")
    assert client.get("/api/restaurants/99").status_code == 404


def test_menu(client, owner, new_user):
    luigi, mario = owner(), owner("mario@example.com")
    place = add(client, luigi).json()["id"]
    item = dish(client, luigi, place).json()
    assert dish(client, mario, place).status_code == 403
    assert dish(client, luigi, place, price=0).status_code == 422
    url = f"/api/menu/{item['id']}"
    changed = client.patch(url, headers=luigi, json={"price_cents": 1300, "available": False})
    assert (changed.json()["price_cents"], changed.json()["available"]) == (1300, False)
    assert client.patch(url, headers=new_user(), json={"price_cents": 1}).status_code == 403
    assert client.get(f"/api/restaurants/{place}").json()["menu"] == [changed.json()]
    assert client.delete(url, headers=mario).status_code == 403
    assert client.delete(url, headers=luigi).status_code == 204
    assert client.get(f"/api/restaurants/{place}").json()["menu"] == []


def test_coupons_belong_to_the_restaurant(client, owner, new_user):
    luigi, mario = owner(), owner("mario@example.com")
    url = f"/api/restaurants/{add(client, luigi).json()['id']}/coupons"
    coupon = {"code": "ten", "kind": "percent", "value": 10}
    made = client.post(url, headers=luigi, json=coupon)
    assert (made.status_code, made.json()["code"], made.json()["uses"]) == (201, "TEN", 0)
    assert client.post(url, headers=luigi, json=coupon).status_code == 409
    assert client.post(url, headers=luigi, json={**coupon, "code": "BIG", "value": 101}).status_code == 422
    for headers in (mario, new_user()):
        assert client.get(url, headers=headers).status_code == 403
        assert client.post(url, headers=headers, json=coupon).status_code == 403
        off = client.patch(f"/api/coupons/{made.json()['id']}", headers=headers, json={"active": False})
        assert off.status_code == 403
