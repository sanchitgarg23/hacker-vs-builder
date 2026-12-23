"""Any restaurant account can change the dishes of another restaurant.

The other restaurant is harmed: a competitor can change its prices, names and
descriptions, or mark its dishes as not available.
Cause: `change_item` in app/menus.py only calls `require_role(user, "restaurant")`
and never checks that the user owns the dish's restaurant.
"""
from app.staff import set_role


def test_only_the_owner_changes_a_dish(client, new_user, db_path):
    owner = new_user("owner@example.com", "password123")
    set_role(db_path, "owner@example.com", "restaurant")
    other = new_user("other@example.com", "password123")
    set_role(db_path, "other@example.com", "restaurant")
    place = client.post(
        "/api/restaurants", headers=owner,
        json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
    )
    if place.status_code != 201:
        raise RuntimeError("no restaurant")
    place_id = place.json()["id"]
    dish = client.post(
        f"/api/restaurants/{place_id}/menu", headers=owner,
        json={"name": "Pizza", "price_cents": 1200},
    )
    if dish.status_code != 201:
        raise RuntimeError("no dish")

    answer = client.patch(
        f"/api/menu/{dish.json()['id']}", headers=other, json={"price_cents": 1}
    )
    menu = client.get(f"/api/restaurants/{place_id}").json()["menu"]
    assert answer.status_code in (403, 404)
    assert menu[0]["price_cents"] == 1200
