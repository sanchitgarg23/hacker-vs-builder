"""The limit per person is checked for each order alone, so a second order passes it.

Harmed: the organizer and the other buyers, because one person can buy all the tickets.
Cause: buy in app/orders.py compares only the quantity of the new order with
max_per_person. It never adds the tickets this person bought in earlier orders.
"""
import time
from datetime import datetime, timezone


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_limit_counts_all_orders_together(client, new_user):
    organizer, buyer = new_user(), new_user()
    starts_at = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    body = {"title": "Jazz Night", "venue": "Blue Hall", "starts_at": starts_at}
    event_id = ok(client.post("/api/events", headers=organizer, json=body), 201).json()["id"]
    url = f"/api/events/{event_id}"
    kind = {"name": "Standing", "price_cents": 2000, "quantity": 10, "max_per_person": 2}
    type_id = ok(client.post(url + "/ticket-types", headers=organizer, json=kind), 201).json()["id"]
    ok(client.post(url + "/publish", headers=organizer), 200)

    def order(quantity):
        items = [{"ticket_type_id": type_id, "quantity": quantity}]
        return client.post("/api/orders", headers=buyer, json={"event_id": event_id, "items": items})

    ok(order(2), 201)
    more = order(1)
    assert 400 <= more.status_code < 500, "A third ticket was sold although the limit is 2"
