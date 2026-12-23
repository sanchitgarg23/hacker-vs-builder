import time
from datetime import datetime, timezone


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * 3600), timezone.utc)
    return moment.isoformat()


def ok(response):
    if response.status_code >= 300:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text[:200]}")
    return response.json() if response.content else None


class Show:
    def __init__(self, client, new_user, hours=72, publish=True, title="Jazz", **kind):
        self.client, self.organizer = client, new_user()
        body = {"title": title, "venue": "Hall", "starts_at": at(hours)}
        self.id = ok(client.post("/api/events", headers=self.organizer, json=body))["id"]
        kind = {"name": "Standing", "price_cents": 2000, "quantity": 20, **kind}
        self.kind = ok(client.post(f"/api/events/{self.id}/ticket-types", headers=self.organizer, json=kind))["id"]
        if publish:
            ok(client.post(f"/api/events/{self.id}/publish", headers=self.organizer))

    def buy(self, headers, quantity=1):
        body = {"event_id": self.id, "items": [{"ticket_type_id": self.kind, "quantity": quantity}]}
        return self.client.post("/api/orders", headers=headers, json=body)


def test_search_text_is_not_sql(client, new_user):
    Show(client, new_user, title="Secret Draft", publish=False)
    found = client.get("/api/events", params={"q": "x%')) OR status = 'draft' OR (casefold(title) LIKE casefold('%x"})
    assert "Secret Draft" not in found.text
