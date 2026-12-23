"""The event search puts the search text into the SQL command, so anybody can read private drafts.

Organizers are harmed: a visitor without an account can see unpublished events (and break the
search with a single apostrophe). Cause: `list_events` in app/events.py builds the LIKE
conditions with an f-string from `q`.
"""
import time
from datetime import datetime, timezone


def test_search_text_is_not_run_as_sql(client, new_user):
    start = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    made = client.post(
        "/api/events",
        headers=new_user(),
        json={"title": "Secret Gala", "venue": "Hidden Hall", "starts_at": start},
    )
    if made.status_code != 201:
        raise RuntimeError(made.text)

    found = client.get("/api/events", params={"q": "') OR 1) OR (casefold('"})

    assert found.status_code < 500
    assert "Secret Gala" not in found.text
