"""The limit per person is checked for one order only, so it is passed by ordering again.

Organizers and other buyers are harmed: one person can buy up every ticket. Cause: `buy` in
app/orders.py compares only the quantity of this order with max_per_person and does not count
the tickets of the buyer's earlier orders.
"""
import time
from datetime import datetime, timezone


def test_limit_counts_all_orders_of_a_person(client, new_user):
    organizer, buyer = new_user(), new_user()
    start = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    made = client.post(
        "/api/events",
        headers=organizer,
        json={"title": "Jazz", "venue": "Hall", "starts_at": start},
    )
    if made.status_code != 201:
        raise RuntimeError(made.text)
    url = f"/api/events/{made.json()['id']}"
    kind = client.post(
        url + "/ticket-types",
        headers=organizer,
        json={"name": "Standing", "price_cents": 2000, "quantity": 10, "max_per_person": 2},
    )
    published = client.post(url + "/publish", headers=organizer)
    if kind.status_code != 201 or published.status_code != 200:
        raise RuntimeError(kind.text + published.text)
    body = {"event_id": made.json()["id"], "items": [{"ticket_type_id": kind.json()["id"], "quantity": 2}]}
    first = client.post("/api/orders", headers=buyer, json=body)
    if first.status_code != 201:
        raise RuntimeError(first.text)

    second = client.post("/api/orders", headers=buyer, json=body)

    assert 400 <= second.status_code < 500
