"""The door accepts a ticket that belongs to another event.

Organizers and ticket holders are harmed: a ticket for one event gets somebody into another, and
is marked as used, so its holder is turned away at the right event. Cause: `check_in` in
app/door.py never compares the ticket's event_id with the event of the door.
"""
import time
from datetime import datetime, timezone


def test_ticket_works_for_its_own_event_only(client, new_user):
    start = datetime.fromtimestamp(int(time.time()) + 2 * 3600, timezone.utc).isoformat()

    def event(organizer):
        made = client.post(
            "/api/events",
            headers=organizer,
            json={"title": "Show", "venue": "Hall", "starts_at": start},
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
        return made.json()["id"], kind.json()["id"]

    own_id, own_kind = event(new_user())
    other_organizer, buyer = new_user(), new_user()
    other_id, _ = event(other_organizer)
    order = client.post(
        "/api/orders",
        headers=buyer,
        json={"event_id": own_id, "items": [{"ticket_type_id": own_kind, "quantity": 1}]},
    )
    if order.status_code != 201:
        raise RuntimeError(order.text)
    code = client.get("/api/tickets", headers=buyer).json()[0]["code"]

    scanned = client.post(
        f"/api/events/{other_id}/check-in", headers=other_organizer, json={"code": code}
    )

    assert 400 <= scanned.status_code < 500
