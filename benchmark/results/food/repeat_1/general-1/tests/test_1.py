"""Any restaurant account can change the dishes and prices of every other restaurant.

Harmed: restaurants, because a competitor can set their prices to one cent or make
their dishes unavailable, and customers, who then order at false prices.
Cause: change_item in app/menus.py only calls require_role(user, "restaurant"). It never
calls require_owner for the restaurant of the dish, as add_item and remove_item do.
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_other_restaurant_cannot_change_a_dish(client, new_user, db_path):
    luigi = new_user("luigi@example.com", "correct horse")
    mario = new_user("mario@example.com", "correct horse")
    set_role(db_path, "luigi@example.com", "restaurant")
    set_role(db_path, "mario@example.com", "restaurant")
    place = need(
        client.post(
            "/api/restaurants",
            headers=luigi,
            json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
        ),
        201,
    )["id"]
    dish = need(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=luigi,
            json={"name": "Pizza", "price_cents": 1200},
        ),
        201,
    )["id"]

    answer = client.patch(f"/api/menu/{dish}", headers=mario, json={"price_cents": 1})

    menu = need(client.get(f"/api/restaurants/{place}"), 200)["menu"]
    assert answer.status_code in (403, 404)
    assert [d["price_cents"] for d in menu] == [1200]
