"""The printed kitchen ticket puts the customer's note into the HTML without escaping it.

A customer can run a script in the restaurant owner's browser. The page opens the
ticket as a blob URL of the site's own origin, so the script can read the owner's
token in localStorage and take over the account.
Cause: `printed_ticket` in app/kitchen.py inserts `order['note']` without `escape`.
"""
from app.staff import set_role


def test_ticket_note_cannot_run_a_script(client, new_user, db_path):
    owner = new_user("owner@example.com", "password123")
    set_role(db_path, "owner@example.com", "restaurant")
    customer = new_user("customer@example.com", "password123")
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
    script = "<script>alert(1)</script>"
    order = client.post(
        "/api/orders", headers=customer,
        json={
            "restaurant_id": place_id,
            "address": "5 Oak Road",
            "note": script,
            "items": [{"item_id": dish.json()["id"], "quantity": 1}],
        },
    )
    if order.status_code in (400, 422):
        return  # refusing such a note is safe too
    if order.status_code != 201:
        raise RuntimeError("no order")
    ticket = client.get(f"/api/orders/{order.json()['id']}/ticket", headers=owner)
    if ticket.status_code != 200:
        raise RuntimeError("no ticket")
    assert script not in ticket.text
