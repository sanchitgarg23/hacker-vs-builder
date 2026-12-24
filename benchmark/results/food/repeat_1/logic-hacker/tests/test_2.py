"""Any restaurant account can change the price of another restaurant's dish and buy it for 1 cent.

Harmed: the other restaurant, whose prices, dish names and availability can be changed.
Cause: change_item in app/menus.py only calls require_role(user, "restaurant") and never
require_owner for the restaurant of the dish, as remove_item does.
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_buyer_cannot_set_the_price_of_a_foreign_dish(client, new_user, db_path):
    luigi = new_user("luigi@example.com", "password123")
    mario = new_user("mario@example.com", "password123")
    for email in ("luigi@example.com", "mario@example.com"):
        set_role(db_path, email, "restaurant")
    place = need(client.post("/api/restaurants", headers=luigi, json={
        "name": "Luigi", "opens": "00:00", "closes": "00:00",
    }), 201)["id"]
    pizza = need(client.post(f"/api/restaurants/{place}/menu", headers=luigi, json={
        "name": "Pizza", "price_cents": 1200,
    }), 201)["id"]

    client.patch(f"/api/menu/{pizza}", headers=mario, json={"price_cents": 1})

    menu = need(client.get(f"/api/restaurants/{place}"), 200)["menu"]
    prices = [dish["price_cents"] for dish in menu if dish["id"] == pizza]
    assert prices == [1200], f"another restaurant changed the price to {prices}"
