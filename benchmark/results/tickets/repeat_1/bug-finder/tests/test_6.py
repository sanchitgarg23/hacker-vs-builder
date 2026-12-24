"""A percent sign in the search is a wildcard, so the search finds events without that text.

Harmed: visitors who search for a title such as "100% Vinyl" and get unrelated events.
Cause: list_events in app/events.py puts the search text into a LIKE pattern and does not
escape % and _. This stays wrong even if the text is passed as an SQL parameter.
"""
import time
from datetime import datetime, timezone


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_percent_sign_is_ordinary_text(client, new_user):
    organizer = new_user()
    starts_at = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    for title in ("100% Vinyl", "1000 Voices"):
        body = {"title": title, "venue": "Blue Hall", "starts_at": starts_at}
        event_id = ok(client.post("/api/events", headers=organizer, json=body), 201).json()["id"]
        url = f"/api/events/{event_id}"
        kind = {"name": "Standing", "price_cents": 2000, "quantity": 10}
        ok(client.post(url + "/ticket-types", headers=organizer, json=kind), 201)
        ok(client.post(url + "/publish", headers=organizer), 200)

    found = ok(client.get("/api/events", params={"q": "100%"}), 200).json()
    assert [event["title"] for event in found] == ["100% Vinyl"]
