"""A ticket for one event is accepted at the door of another event.

Harmed: the organizer, who lets in people without a ticket for this event, and the ticket
holder, whose ticket is marked as used at the wrong door and no longer opens the right one.
Cause: check_in in app/door.py finds the ticket by its code only and never compares
ticket["event_id"] with the event in the address.
"""
import time
from datetime import datetime, timezone


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_ticket_of_another_event_is_refused(client, new_user):
    organizer, buyer = new_user(), new_user()
    starts_at = datetime.fromtimestamp(int(time.time()) + 3600, timezone.utc).isoformat()
    events = []
    for title in ("Cheap Matinee", "Grand Gala"):
        body = {"title": title, "venue": "Blue Hall", "starts_at": starts_at}
        event_id = ok(client.post("/api/events", headers=organizer, json=body), 201).json()["id"]
        url = f"/api/events/{event_id}"
        kind = {"name": "Standing", "price_cents": 2000, "quantity": 10}
        type_id = ok(client.post(url + "/ticket-types", headers=organizer, json=kind), 201).json()["id"]
        ok(client.post(url + "/publish", headers=organizer), 200)
        events.append((event_id, type_id))
    (matinee, matinee_type), (gala, _) = events
    order = {"event_id": matinee, "items": [{"ticket_type_id": matinee_type, "quantity": 1}]}
    ok(client.post("/api/orders", headers=buyer, json=order), 201)
    code = ok(client.get("/api/tickets", headers=buyer), 200).json()[0]["code"]

    wrong = client.post(f"/api/events/{gala}/check-in", headers=organizer, json={"code": code})
    assert 400 <= wrong.status_code < 500, "The gala let in a ticket for the matinee"
