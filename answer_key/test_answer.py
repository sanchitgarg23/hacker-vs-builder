"""The planted bug: a logged-in user can read another user's order by its number."""


def test_other_users_order_is_private(client, new_user):
    owner, stranger = new_user(), new_user()
    placed = client.post(
        "/api/orders",
        headers=owner,
        json={"address": "77 Private Lane", "items": [{"product_id": 1, "quantity": 1}]},
    )
    if placed.status_code != 201:
        raise RuntimeError("could not place the order")
    url = f"/api/orders/{placed.json()['id']}"
    mine = client.get(url, headers=owner)
    if mine.status_code != 200:
        raise RuntimeError("the owner cannot read the order")
    response = client.get(url, headers=stranger)
    assert response.status_code in (403, 404)
    assert "77 Private Lane" not in response.text
