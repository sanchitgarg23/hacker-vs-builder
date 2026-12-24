"""A ticket for one event is accepted at the door of another event.

Harmed: organizers, because a cheap or free ticket opens the door of an expensive event,
and ticket holders, because their ticket is used up at the wrong event.
Cause: check_in() in app/door.py finds the ticket by its code only. It never compares
ticket["event_id"] with the event of the door.
"""
import time
from datetime import datetime, timezone


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_ticket_works_only_for_its_own_event(client, new_user):
    buyer = new_user()
    start = datetime.fromtimestamp(int(time.time()) + 2 * 3600, timezone.utc).isoformat()

    def published(title, price):
        organizer = new_user()
        event = need(client.post("/api/events", headers=organizer, json={
            "title": title, "venue": "Blue Hall", "starts_at": start}), 201)
        url = f"/api/events/{event['id']}"
        kind = need(client.post(url + "/ticket-types", headers=organizer, json={
            "name": "Seat", "price_cents": price, "quantity": 5}), 201)
        need(client.post(url + "/publish", headers=organizer), 200)
        return organizer, event["id"], kind["id"]

    _, free_event, free_kind = published("Free Talk", 0)
    gala_organizer, gala_event, _ = published("Gala", 50000)
    need(client.post("/api/orders", headers=buyer, json={
        "event_id": free_event,
        "items": [{"ticket_type_id": free_kind, "quantity": 1}]}), 201)
    ticket = need(client.get("/api/tickets", headers=buyer), 200)[0]

    answer = client.post(f"/api/events/{gala_event}/check-in", headers=gala_organizer,
                         json={"code": ticket["code"]})

    assert 400 <= answer.status_code < 500, (
        f"a ticket for another event was accepted: {answer.status_code} {answer.text}"
    )
