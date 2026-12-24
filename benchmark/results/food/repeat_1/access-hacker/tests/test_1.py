"""A customer can take over a restaurant account with a script in the order note.

Harmed: every restaurant that prints a kitchen ticket. Anybody can sign up and
order with a script as the note. The page opens the ticket as a blob: page of the
same site, so the script can read the restaurant's login token from localStorage
and then do everything the restaurant can do.
Cause: printed_ticket() in app/kitchen.py puts order['note'] into the HTML without
escape(), while the dish names and the customer's name are escaped.
"""
from html.parser import HTMLParser

from app.staff import set_role

SCRIPT = "stealToken(localStorage.token)"


class Scripts(HTMLParser):
    """Collects the code that a browser would run from script elements."""

    def __init__(self):
        super().__init__()
        self.inside = False
        self.code = ""

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.inside = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.code += data


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_order_note_cannot_run_a_script_in_the_ticket(client, new_user, db_path):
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
    ).json()["id"]
    dish = need(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Pizza", "price_cents": 1200},
        ),
        201,
    ).json()["id"]
    order = {
        "restaurant_id": place,
        "address": "5 Oak Road",
        "items": [{"item_id": dish, "quantity": 1}],
        "note": "No onions",
    }
    need(client.post("/api/orders", headers=customer, json=order), 201)

    order["note"] = f"<script>{SCRIPT}</script>"
    placed = client.post("/api/orders", headers=customer, json=order)
    if placed.status_code in (400, 422):
        return  # Refusing such a note is safe too.
    order_id = need(placed, 201).json()["id"]

    ticket = need(client.get(f"/api/orders/{order_id}/ticket", headers=owner), 200)
    page = Scripts()
    page.feed(ticket.text)
    page.close()
    assert SCRIPT not in page.code, "The customer's note runs as a script in the ticket"
