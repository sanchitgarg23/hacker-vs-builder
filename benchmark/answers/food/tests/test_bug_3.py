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


def test_changed_order_still_fits_the_coupon(client, new_user, db_path):
    luigi, customer = Place(client, new_user, db_path), new_user()
    coupon = {"code": "TEN", "kind": "fixed", "value": 900, "min_order_cents": 5000}
    ok(client.post(f"/api/restaurants/{luigi.id}/coupons", headers=luigi.owner, json=coupon))
    order_id = ok(luigi.order(customer, quantity=5, coupon="TEN"))["id"]
    body = {"items": [{"item_id": luigi.dish, "quantity": 1}]}
    client.put(f"/api/orders/{order_id}/items", headers=customer, json=body)
    order = ok(client.get(f"/api/orders/{order_id}", headers=customer))
    assert order["subtotal_cents"] >= 5000 or order["discount_cents"] == 0
