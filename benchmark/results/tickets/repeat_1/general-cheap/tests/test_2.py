"""A ticket can be returned while it is offered to somebody, and accepting the offer revives it.

Organizers are harmed: the buyer gets the money back, then the other account accepts and holds a
valid ticket that was paid back (and may also have been sold again). Cause: `refund` in
app/refunds.py refuses only 'used' and 'refunded' tickets, not 'transferring' ones.
"""
import time
from datetime import datetime, timezone


def test_offered_ticket_cannot_be_returned(client, new_user):
    organizer, buyer = new_user(), new_user()
    new_user("friend@example.com", "password123")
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
        json={"name": "Standing", "price_cents": 2000, "quantity": 5},
    )
    published = client.post(url + "/publish", headers=organizer)
    if kind.status_code != 201 or published.status_code != 200:
        raise RuntimeError(kind.text + published.text)
    order = client.post(
        "/api/orders",
        headers=buyer,
        json={"event_id": made.json()["id"], "items": [{"ticket_type_id": kind.json()["id"], "quantity": 1}]},
    )
    if order.status_code != 201:
        raise RuntimeError(order.text)
    ticket_id = client.get("/api/tickets", headers=buyer).json()[0]["id"]
    offer = client.post(
        f"/api/tickets/{ticket_id}/transfer", headers=buyer, json={"email": "friend@example.com"}
    )
    if offer.status_code != 201:
        raise RuntimeError(offer.text)

    returned = client.post(f"/api/tickets/{ticket_id}/refund", headers=buyer)

    assert 400 <= returned.status_code < 500
