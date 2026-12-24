"""The organizer or door staff of one event can check in tickets of another event.

Harmed: a holder whose ticket is used up at the wrong door and is then refused at the right one,
and the organizer of the wrong event, whose door lets in people without a ticket for it.
Cause: check_in() in app/door.py finds the ticket by its code only and never compares
ticket["event_id"] with the event of the door.
"""
import time
from datetime import datetime, timezone


def test_ticket_is_refused_at_the_door_of_another_event(client, new_user):
    def must(response, status):
        if response.status_code != status:
            raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
        return response.json()

    starts_at = datetime.fromtimestamp(int(time.time()) + 2 * 3600, timezone.utc).isoformat()

    def published_event(organizer, title):
        event = must(
            client.post(
                "/api/events",
                headers=organizer,
                json={"title": title, "venue": "Blue Hall", "starts_at": starts_at},
            ),
            201,
        )
        url = f"/api/events/{event['id']}"
        kind = must(
            client.post(
                url + "/ticket-types",
                headers=organizer,
                json={"name": "Standing", "price_cents": 2000, "quantity": 10},
            ),
            201,
        )
        must(client.post(url + "/publish", headers=organizer), 200)
        return event["id"], kind["id"]

    jazz_id, jazz_type = published_event(new_user(), "Jazz Night")
    other_organizer = new_user()
    other_id, _ = published_event(other_organizer, "Rock Day")

    buyer = new_user()
    must(
        client.post(
            "/api/orders",
            headers=buyer,
            json={"event_id": jazz_id, "items": [{"ticket_type_id": jazz_type, "quantity": 1}]},
        ),
        201,
    )
    code = must(client.get("/api/tickets", headers=buyer), 200)[0]["code"]

    answer = client.post(
        f"/api/events/{other_id}/check-in", headers=other_organizer, json={"code": code}
    )

    assert 400 <= answer.status_code < 500, (
        "the door of another event accepted and used up this ticket"
    )
