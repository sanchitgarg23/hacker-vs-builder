"""The printed kitchen ticket puts the customer's order note into the HTML without escaping it.

Harmed: the restaurant owner. Any customer can write a note with a script in it. When the owner
presses "Print", the page opens the ticket as a text/html blob, which has the site's own origin.
The script then runs there and can read the owner's login token from localStorage.

Cause: `printed_ticket` in app/kitchen.py builds the note with `{order['note']}`, while the dish
names and the customer's name go through `escape()`.
"""
from html.parser import HTMLParser

from app.staff import set_role

NOTE = "<script>stolen()</script><img src=x onerror=stolen()>"


class ActiveContent(HTMLParser):
    """Collects the places where the text of the note would run as a script."""

    def __init__(self):
        super().__init__()
        self.in_script = False
        self.found = []

    def handle_starttag(self, tag, attrs):
        self.in_script = tag == "script"
        for name, value in attrs:
            if name.startswith("on") and "stolen" in (value or ""):
                self.found.append(f"<{tag} {name}={value}>")

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script and "stolen" in data:
            self.found.append(f"<script>{data}</script>")


def prepared(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_order_note_cannot_run_scripts_in_the_ticket(client, new_user, db_path):
    owner = new_user("luigi@example.com")
    set_role(db_path, "luigi@example.com", "restaurant")
    customer = new_user()

    place = prepared(
        client.post(
            "/api/restaurants",
            headers=owner,
            json={"name": "Luigi", "opens": "00:00", "closes": "00:00"},
        ),
        201,
    ).json()["id"]
    dish = prepared(
        client.post(
            f"/api/restaurants/{place}/menu",
            headers=owner,
            json={"name": "Pizza", "price_cents": 1200},
        ),
        201,
    ).json()["id"]

    order = client.post(
        "/api/orders",
        headers=customer,
        json={
            "restaurant_id": place,
            "items": [{"item_id": dish, "quantity": 1}],
            "address": "5 Oak Road",
            "note": NOTE,
        },
    )
    if order.status_code in (400, 422):
        return  # Refusing such a note is safe too.
    order_id = prepared(order, 201).json()["id"]

    ticket = prepared(client.get(f"/api/orders/{order_id}/ticket", headers=owner), 200)
    parser = ActiveContent()
    parser.feed(ticket.text)
    parser.close()
    assert parser.found == [], f"The customer's note runs as a script in the ticket: {parser.found}"
