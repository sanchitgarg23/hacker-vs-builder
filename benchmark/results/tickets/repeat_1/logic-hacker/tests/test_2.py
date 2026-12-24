"""The limit per person can be passed by placing several orders.

Harmed: other buyers and the organizer. One person can buy every ticket of an event,
although the limit must count all orders of that person together.
Cause: buy() in app/orders.py compares max_per_person only with the quantity of the
current order. It never counts the tickets the person bought earlier.
"""
import time
from datetime import datetime, timezone


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_limit_counts_all_orders(client, new_user):
    organizer, buyer = new_user(), new_user()
    start = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    event = need(client.post("/api/events", headers=organizer, json={
        "title": "Jazz Night", "venue": "Blue Hall", "starts_at": start}), 201)
    url = f"/api/events/{event['id']}"
    kind = need(client.post(url + "/ticket-types", headers=organizer, json={
        "name": "Seat", "price_cents": 2000, "quantity": 10, "max_per_person": 2}), 201)
    need(client.post(url + "/publish", headers=organizer), 200)

    def order(quantity):
        return client.post("/api/orders", headers=buyer, json={
            "event_id": event["id"],
            "items": [{"ticket_type_id": kind["id"], "quantity": quantity}]})

    need(order(2), 201)
    second = order(1)
    held = len(need(client.get("/api/tickets", headers=buyer), 200))

    assert held == 2, (
        f"the limit is 2 per person, but a second order (status {second.status_code}) "
        f"brought the buyer to {held} tickets"
    )
