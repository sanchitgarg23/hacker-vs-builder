"""The organizer's income uses today's price instead of the price that was paid.

Organizers are harmed: after a price change the income of earlier sales is wrong. Cause:
`event_sales` in app/sales.py sums ticket_types.price_cents instead of tickets.price_cents.
"""
import time
from datetime import datetime, timezone


def test_income_is_what_was_really_paid(client, new_user):
    organizer, buyer = new_user(), new_user()
    start = datetime.fromtimestamp(int(time.time()) + 72 * 3600, timezone.utc).isoformat()
    made = client.post(
        "/api/events",
        headers=organizer,
        json={"title": "Jazz", "venue": "Hall", "starts_at": start},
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
    order = client.post(
        "/api/orders",
        headers=buyer,
        json={"event_id": made.json()["id"], "items": [{"ticket_type_id": kind.json()["id"], "quantity": 1}]},
    )
    changed = client.patch(
        f"/api/ticket-types/{kind.json()['id']}", headers=organizer, json={"price_cents": 5000}
    )
    if order.status_code != 201 or changed.status_code != 200:
        raise RuntimeError(order.text + changed.text)

    sales = client.get(url + "/sales", headers=organizer)

    assert sales.status_code == 200
    assert sales.json()["income_cents"] == 2000
