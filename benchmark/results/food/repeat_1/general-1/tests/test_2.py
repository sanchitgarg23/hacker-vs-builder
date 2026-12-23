"""The order note is put into the kitchen ticket as raw HTML, so a customer can run scripts there.

Harmed: restaurants. The page opens the ticket as a blob of the site itself, so a script in
the note can read the owner's login token from localStorage and take over the session.
Cause: printed_ticket in app/kitchen.py escapes the dish names and the customer's name, but
inserts order['note'] without escape().
"""
from app.staff import set_role


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_note_is_not_html_in_the_ticket(client, new_user, db_path):
    owner = new_user("luigi@example.com", "correct horse")
    set_role(db_path, "luigi@example.com", "restaurant")
    customer = new_user("ana@example.com", "correct horse")
    place = need(
        client.post(
            "/api/restaurants",
            headers=owner,
            json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
        ),
        201,
    )["id"]
    dish = need(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Pizza", "price_cents": 1200},
        ),
        201,
    )["id"]
    body = {
        "restaurant_id": place,
        "address": "5 Oak Road",
        "items": [{"item_id": dish, "quantity": 1}],
        "note": "<img src=x onerror=alert(1)>",
    }
    placed = client.post("/api/orders", headers=customer, json=body)
    if placed.status_code in (400, 422):
        return  # Refusing such a note is safe too.
    order_id = need(placed, 201)["id"]

    ticket = client.get(f"/api/orders/{order_id}/ticket", headers=owner)
    if ticket.status_code != 200:
        raise RuntimeError(f"No ticket: {ticket.status_code} {ticket.text}")
    assert "<img" not in ticket.text.lower()
