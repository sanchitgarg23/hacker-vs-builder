"""A restaurant account can change the dishes of another restaurant.

Harmed: every restaurant. A competitor can set its prices to one cent, rename its
dishes or make them unavailable.
Cause: change_item() in app/menus.py only calls require_role(user, "restaurant").
It never calls require_owner() for the restaurant of the dish, as remove_item() does.
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_only_the_owner_changes_a_dish(client, new_user, db_path):
    luigi = new_user("luigi@example.com", "correct horse")
    set_role(db_path, "luigi@example.com", "restaurant")
    mario = new_user("mario@example.com", "correct horse")
    set_role(db_path, "mario@example.com", "restaurant")
    place = need(
        client.post(
            "/api/restaurants",
            headers=luigi,
            json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
        ),
        201,
    ).json()["id"]
    dish = need(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=luigi,
            json={"name": "Pizza", "price_cents": 1200},
        ),
        201,
    ).json()["id"]

    attack = client.patch(f"/api/menu/{dish}", headers=mario, json={"price_cents": 1})

    menu = need(client.get(f"/api/restaurants/{place}"), 200).json()["menu"]
    prices = [item["price_cents"] for item in menu]
    assert attack.status_code in (403, 404) and prices == [1200], (
        f"Another restaurant's change got {attack.status_code}, prices are now {prices}"
    )
