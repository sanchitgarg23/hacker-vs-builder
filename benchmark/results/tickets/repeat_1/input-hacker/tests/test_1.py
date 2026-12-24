"""The public event search puts the search text into the SQL command (SQL injection).

Who is harmed: every organizer with a private draft. Anybody, even without an account, can
read all drafts with a crafted search. The same hole lets them ask questions about other
tables, and an ordinary search with an apostrophe breaks the SQL.
Cause: list_events() in app/events.py builds the LIKE parts with an f-string: '%{q}%'.
"""
from datetime import datetime, timedelta, timezone


def test_search_text_is_not_run_as_sql(client, new_user):
    starts_at = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    created = client.post(
        "/api/events",
        headers=new_user(),
        json={"title": "Unannounced Reunion", "venue": "Hidden Hall", "starts_at": starts_at},
    )
    if created.status_code != 201:
        raise RuntimeError(f"Could not create a draft: {created.status_code} {created.text}")

    # The text closes the brackets of the search and adds its own condition.
    attack = "zzz')) OR status='draft' OR (casefold('"
    found = client.get("/api/events", params={"q": attack})

    # An empty list or a refusal is fine. The draft must stay private.
    assert found.status_code < 500 and "Unannounced Reunion" not in found.text, (
        f"The search ran user text as SQL: {found.status_code} {found.text}"
    )
