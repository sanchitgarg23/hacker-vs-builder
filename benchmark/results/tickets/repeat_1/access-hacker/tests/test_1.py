"""The public event search allows SQL injection, so a visitor without an account can read private drafts.

Harmed: every organizer with a draft, which only the organizer may see. The same hole lets a
visitor test conditions on any other table, such as ticket codes and password hashes.
Cause: list_events() in app/events.py puts the search text `q` straight into the SQL string
(LIKE casefold('%{q}%')) instead of passing it as a parameter.
"""
import time
from datetime import datetime, timezone


def test_search_does_not_reveal_drafts(client, new_user):
    organizer = new_user()
    title = "Secret Reunion Show"
    starts_at = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    draft = client.post(
        "/api/events",
        headers=organizer,
        json={"title": title, "venue": "Hidden Cellar", "starts_at": starts_at},
    )
    if draft.status_code != 201:
        raise RuntimeError(f"could not add the draft: {draft.status_code} {draft.text}")
    normal = client.get("/api/events", params={"q": "Secret"})
    if normal.status_code != 200 or title in normal.text:
        raise RuntimeError(f"the normal search does not work: {normal.status_code} {normal.text}")

    # The text is used twice in the query, so it closes and reopens the brackets each time.
    attack = "x') OR status='draft') OR (title=('y"
    answer = client.get("/api/events", params={"q": attack})

    assert title not in answer.text, "a visitor can read somebody else's draft event"
