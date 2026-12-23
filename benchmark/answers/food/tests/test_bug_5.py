import time
from datetime import datetime, timezone

from app.staff import set_role


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * 3600), timezone.utc)
    return moment.isoformat()


def ok(response):
    if response.status_code >= 300:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text[:200]}")
    return response.json() if response.content else None


class Place:
    def __init__(self, client, new_user, db_path, email="owner@example.com"):
        self.client = client
        self.owner = new_user(email)
        set_role(db_path, email, "restaurant")
        body = {"name": "Luigi", "opens": "00:00", "closes": "00:00"}
        self.id = ok(client.post("/api/restaurants", headers=self.owner, json=body))["id"]
        dish = {"name": "Pizza", "price_cents": 1000}
        self.dish = ok(client.post(f"/api/restaurants/{self.id}/menu", headers=self.owner, json=dish))["id"]

    def order(self, headers, quantity=1, **more):
        body = {"restaurant_id": self.id, "address": "5 Oak Road", "items": [{"item_id": self.dish, "quantity": quantity}]}
        return self.client.post("/api/orders", headers=headers, json={**body, **more})


def test_open_past_midnight(client, new_user, db_path, monkeypatch):
    luigi = Place(client, new_user, db_path)
    url = f"/api/restaurants/{luigi.id}"
    ok(client.patch(url, headers=luigi.owner, json={"opens": "18:00", "closes": "02:00"}))
    midnight = int(datetime(2026, 5, 4, tzinfo=timezone.utc).timestamp())
    seen = {}
    for hour in (1, 3, 12, 20):
        monkeypatch.setattr("app.clock.now", lambda hour=hour: midnight + hour * 3600)
        seen[hour] = ok(client.get(url))["open_now"]
    assert seen == {1: True, 3: False, 12: False, 20: True}
