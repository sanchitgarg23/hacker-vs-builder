"""A ticket for one event is accepted at the door of a different event.

Harmed: organizers, whose door lets in people with a (cheaper) ticket for something else, and
the holder, whose ticket is then used up for the event it was bought for.
Cause: check_in in app/door.py never compares ticket["event_id"] with the event of the door.
"""
import time
from datetime import datetime, timezone


def test_ticket_works_only_for_its_own_event(client, new_user):
    starts = datetime.fromtimestamp(int(time.time()) + 2 * 3600, timezone.utc).isoformat()

    def ok(response, status):
        if response.status_code != status:
            raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
        return response.json()

    def published(organizer, title):
        event = ok(client.post("/api/events", headers=organizer, json={
            "title": title, "venue": "Hall", "starts_at": starts}), 201)["id"]
        kind = ok(client.post(f"/api/events/{event}/ticket-types", headers=organizer, json={
            "name": "Standing", "price_cents": 1000, "quantity": 5}), 201)["id"]
        ok(client.post(f"/api/events/{event}/publish", headers=organizer), 200)
        return event, kind

    cheap, cheap_type = published(new_user(), "Cheap Show")
    other_organizer = new_user()
    other, _ = published(other_organizer, "Expensive Show")
    buyer = new_user()
    ok(client.post("/api/orders", headers=buyer, json={
        "event_id": cheap, "items": [{"ticket_type_id": cheap_type, "quantity": 1}]}), 201)
    ticket = ok(client.get("/api/tickets", headers=buyer), 200)[0]

    scan = client.post(
        f"/api/events/{other}/check-in", headers=other_organizer, json={"code": ticket["code"]}
    )
    assert 400 <= scan.status_code < 500, "the door of another event accepted the ticket"
    after = ok(client.get("/api/tickets", headers=buyer), 200)[0]
    assert after["status"] == "valid", "the ticket was used up by another event"
