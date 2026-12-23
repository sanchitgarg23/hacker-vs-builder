"""The limit per person can be passed by placing several orders.

Harmed: the organizer and other buyers, because one person can buy up all the tickets.
Cause: buy in app/orders.py compares max_per_person only with the quantity of the current
order and never counts the tickets from earlier orders of the same person.
"""
import time
from datetime import datetime, timezone


def test_limit_counts_all_orders_together(client, new_user):
    starts = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()

    def ok(response, status):
        if response.status_code != status:
            raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
        return response.json()

    organizer, buyer = new_user(), new_user()
    event = ok(client.post("/api/events", headers=organizer, json={
        "title": "Jazz Night", "venue": "Hall", "starts_at": starts}), 201)["id"]
    kind = ok(client.post(f"/api/events/{event}/ticket-types", headers=organizer, json={
        "name": "Standing", "price_cents": 2000, "quantity": 20, "max_per_person": 2}), 201)["id"]
    ok(client.post(f"/api/events/{event}/publish", headers=organizer), 200)
    order = {"event_id": event, "items": [{"ticket_type_id": kind, "quantity": 2}]}
    ok(client.post("/api/orders", headers=buyer, json=order), 201)

    second = client.post("/api/orders", headers=buyer, json=order)
    assert 400 <= second.status_code < 500, "a second order passed the limit per person"
    assert len(ok(client.get("/api/tickets", headers=buyer), 200)) == 2
