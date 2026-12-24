"""A price change rewrites the income from tickets that were already sold.

Harmed: the organizer, who sees money that was never paid (or misses money that was).
Cause: event_sales() in app/sales.py adds up ticket_types.price_cents, the price of
today, instead of tickets.price_cents, the price that was really paid.
"""
import time
from datetime import datetime, timezone


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_income_is_what_was_paid(client, new_user):
    organizer, buyer = new_user(), new_user()
    start = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    event = need(client.post("/api/events", headers=organizer, json={
        "title": "Jazz Night", "venue": "Blue Hall", "starts_at": start}), 201)
    url = f"/api/events/{event['id']}"
    kind = need(client.post(url + "/ticket-types", headers=organizer, json={
        "name": "Seat", "price_cents": 2000, "quantity": 10}), 201)
    need(client.post(url + "/publish", headers=organizer), 200)
    order = need(client.post("/api/orders", headers=buyer, json={
        "event_id": event["id"],
        "items": [{"ticket_type_id": kind["id"], "quantity": 2}]}), 201)
    if order["total_cents"] != 4000:
        raise RuntimeError(f"unexpected order total: {order}")
    need(client.patch(f"/api/ticket-types/{kind['id']}", headers=organizer,
                      json={"price_cents": 5000}), 200)

    sales = need(client.get(url + "/sales", headers=organizer), 200)

    assert sales["income_cents"] == 4000, (
        f"4000 cents were paid, but the income shows {sales['income_cents']}"
    )
