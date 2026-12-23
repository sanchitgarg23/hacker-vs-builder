"""The income of an event is wrong after a price change.

Harmed: the organizer, who sees money that was never paid (or misses money that was).
Cause: event_sales in app/sales.py adds up ticket_types.price_cents, the price of today,
instead of tickets.price_cents, the price that was paid.
"""
import time
from datetime import datetime, timezone


def test_income_is_what_was_really_paid(client, new_user):
    starts = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()

    def ok(response, status):
        if response.status_code != status:
            raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
        return response.json()

    organizer, buyer = new_user(), new_user()
    event = ok(client.post("/api/events", headers=organizer, json={
        "title": "Jazz Night", "venue": "Hall", "starts_at": starts}), 201)["id"]
    kind = ok(client.post(f"/api/events/{event}/ticket-types", headers=organizer, json={
        "name": "Standing", "price_cents": 2000, "quantity": 10}), 201)["id"]
    ok(client.post(f"/api/events/{event}/publish", headers=organizer), 200)
    order = ok(client.post("/api/orders", headers=buyer, json={
        "event_id": event, "items": [{"ticket_type_id": kind, "quantity": 2}]}), 201)
    if order["total_cents"] != 4000:
        raise RuntimeError(f"unexpected total: {order}")
    ok(client.patch(f"/api/ticket-types/{kind}", headers=organizer, json={"price_cents": 5000}), 200)

    sales = ok(client.get(f"/api/events/{event}/sales", headers=organizer), 200)
    assert sales["income_cents"] == 4000, "the income is not what the buyer paid"
    assert sales["ticket_types"][0]["income_cents"] == 4000
