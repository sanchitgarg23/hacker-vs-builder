"""Searching for a text with an apostrophe crashes with status 500.

Harmed: every visitor who searches for a name like O'Brien, and the organizer of that event,
which cannot be found.
Cause: list_events in app/events.py writes the search text straight into the SQL statement,
so the apostrophe ends the SQL string too early.
"""
import time
from datetime import datetime, timezone


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_search_with_an_apostrophe(client, new_user):
    organizer = new_user()
    starts_at = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    body = {"title": "O'Brien Live", "venue": "Blue Hall", "starts_at": starts_at}
    event_id = ok(client.post("/api/events", headers=organizer, json=body), 201).json()["id"]
    url = f"/api/events/{event_id}"
    kind = {"name": "Standing", "price_cents": 2000, "quantity": 10}
    ok(client.post(url + "/ticket-types", headers=organizer, json=kind), 201)
    ok(client.post(url + "/publish", headers=organizer), 200)

    found = client.get("/api/events", params={"q": "O'Brien"})
    assert found.status_code == 200, "The search crashed"
    assert [event["id"] for event in found.json()] == [event_id]
