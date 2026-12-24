"""A ticket that is offered to somebody else can still be returned for money.

Harmed: the organizer. The offer stays open after the refund, so the other person can still
accept it and gets a valid ticket that was already paid back and is on sale again.
Cause: refund in app/refunds.py refuses only the statuses "used" and "refunded", not
"transferring".
"""
import time
from datetime import datetime, timezone


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_offered_ticket_cannot_be_returned(client, new_user):
    organizer, buyer = new_user(), new_user()
    new_user("friend@example.com", "correct horse")
    starts_at = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    body = {"title": "Jazz Night", "venue": "Blue Hall", "starts_at": starts_at}
    event_id = ok(client.post("/api/events", headers=organizer, json=body), 201).json()["id"]
    url = f"/api/events/{event_id}"
    kind = {"name": "Standing", "price_cents": 2000, "quantity": 10}
    type_id = ok(client.post(url + "/ticket-types", headers=organizer, json=kind), 201).json()["id"]
    ok(client.post(url + "/publish", headers=organizer), 200)
    order = {"event_id": event_id, "items": [{"ticket_type_id": type_id, "quantity": 1}]}
    ok(client.post("/api/orders", headers=buyer, json=order), 201)
    ticket_id = ok(client.get("/api/tickets", headers=buyer), 200).json()[0]["id"]
    offer = {"email": "friend@example.com"}
    ok(client.post(f"/api/tickets/{ticket_id}/transfer", headers=buyer, json=offer), 201)

    back = client.post(f"/api/tickets/{ticket_id}/refund", headers=buyer)
    assert 400 <= back.status_code < 500, "A ticket with an open offer was paid back"
