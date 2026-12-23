"""A ticket can be returned for money while it is offered to another account.

Harmed: the organizer. The offer stays open after the refund, and accepting it makes the
refunded ticket valid again: free entry, and more valid tickets than the event has.
Cause: refund in app/refunds.py refuses only "used" and "refunded", not "transferring".
"""
import time
from datetime import datetime, timezone


def test_offered_ticket_cannot_be_returned(client, new_user):
    starts = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()

    def ok(response, status):
        if response.status_code != status:
            raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
        return response.json()

    organizer, buyer = new_user(), new_user()
    new_user("friend@example.com", "long password")
    event = ok(client.post("/api/events", headers=organizer, json={
        "title": "Jazz Night", "venue": "Hall", "starts_at": starts}), 201)["id"]
    kind = ok(client.post(f"/api/events/{event}/ticket-types", headers=organizer, json={
        "name": "Standing", "price_cents": 2000, "quantity": 1}), 201)["id"]
    ok(client.post(f"/api/events/{event}/publish", headers=organizer), 200)
    ok(client.post("/api/orders", headers=buyer, json={
        "event_id": event, "items": [{"ticket_type_id": kind, "quantity": 1}]}), 201)
    ticket = ok(client.get("/api/tickets", headers=buyer), 200)[0]["id"]
    ok(client.post(f"/api/tickets/{ticket}/transfer", headers=buyer,
                   json={"email": "friend@example.com"}), 201)

    back = client.post(f"/api/tickets/{ticket}/refund", headers=buyer)
    assert 400 <= back.status_code < 500, "a ticket with an open offer was paid back"
    assert ok(client.get("/api/refunds", headers=buyer), 200) == []
