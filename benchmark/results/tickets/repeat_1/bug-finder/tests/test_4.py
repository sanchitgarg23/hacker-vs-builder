"""The income changes for tickets already sold when the organizer sets a new price.

Harmed: the organizer, who sees an income that nobody paid.
Cause: event_sales in app/sales.py adds up ticket_types.price_cents, the price of today,
instead of tickets.price_cents, the price that was paid.
"""
import time
from datetime import datetime, timezone


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_income_is_what_was_paid(client, new_user):
    organizer, buyer = new_user(), new_user()
    starts_at = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    body = {"title": "Jazz Night", "venue": "Blue Hall", "starts_at": starts_at}
    event_id = ok(client.post("/api/events", headers=organizer, json=body), 201).json()["id"]
    url = f"/api/events/{event_id}"
    kind = {"name": "Standing", "price_cents": 2000, "quantity": 10}
    type_id = ok(client.post(url + "/ticket-types", headers=organizer, json=kind), 201).json()["id"]
    ok(client.post(url + "/publish", headers=organizer), 200)
    order = {"event_id": event_id, "items": [{"ticket_type_id": type_id, "quantity": 2}]}
    ok(client.post("/api/orders", headers=buyer, json=order), 201)
    price = {"price_cents": 5000}
    ok(client.patch(f"/api/ticket-types/{type_id}", headers=organizer, json=price), 200)

    sales = ok(client.get(url + "/sales", headers=organizer), 200).json()
    assert sales["income_cents"] == 4000, "Two tickets were paid with 2000 each"
