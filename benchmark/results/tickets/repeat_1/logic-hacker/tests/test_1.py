"""A ticket can be returned for money while it is offered to somebody else.

Harmed: the organizer, and other buyers. The buyer gets the money back, the ticket goes
back on sale, and the transfer stays open. When the other person accepts it, the refunded
ticket becomes valid again: free entry, and more valid tickets than there are.
Cause: refund() in app/refunds.py refuses only the statuses "used" and "refunded", not
"transferring". accept() in app/transfers.py then sets the ticket to "valid".
"""
import time
from datetime import datetime, timezone


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_offered_ticket_cannot_be_returned(client, new_user):
    organizer, buyer = new_user(), new_user()
    new_user("friend@example.com")
    start = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    event = need(client.post("/api/events", headers=organizer, json={
        "title": "Jazz Night", "venue": "Blue Hall", "starts_at": start}), 201)
    url = f"/api/events/{event['id']}"
    kind = need(client.post(url + "/ticket-types", headers=organizer, json={
        "name": "Seat", "price_cents": 2000, "quantity": 1}), 201)
    need(client.post(url + "/publish", headers=organizer), 200)
    need(client.post("/api/orders", headers=buyer, json={
        "event_id": event["id"],
        "items": [{"ticket_type_id": kind["id"], "quantity": 1}]}), 201)
    ticket = need(client.get("/api/tickets", headers=buyer), 200)[0]
    need(client.post(f"/api/tickets/{ticket['id']}/transfer", headers=buyer,
                     json={"email": "friend@example.com"}), 201)

    answer = client.post(f"/api/tickets/{ticket['id']}/refund", headers=buyer)
    refunds = need(client.get("/api/refunds", headers=buyer), 200)

    assert refunds == [], (
        f"an offered ticket was paid back (status {answer.status_code}): {refunds}"
    )
