"""The public event search puts the search text straight into the SQL command (SQL injection).

Harmed: every organizer and user. A visitor without an account can read private drafts, and
with a UNION also other tables. An honest search with an apostrophe crashes for the same reason.
Cause: list_events in app/events.py builds the LIKE conditions with an f-string from q.
"""
import time
from datetime import datetime, timezone


def test_search_text_cannot_reveal_drafts(client, new_user):
    starts = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    made = client.post(
        "/api/events",
        headers=new_user(),
        json={"title": "Secret Reunion", "venue": "Hidden Barn", "starts_at": starts},
    )
    if made.status_code != 201:
        raise RuntimeError(f"could not add the draft: {made.text}")
    plain = client.get("/api/events")
    if plain.status_code != 200 or plain.json() != []:
        raise RuntimeError(f"the normal list is not empty: {plain.text}")

    attack = "zzz')) OR status='draft' OR (title LIKE ('zzz"
    answer = client.get("/api/events", params={"q": attack})
    assert "Secret Reunion" not in answer.text, "a visitor read a private draft through the search"
