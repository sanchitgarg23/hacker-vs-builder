"""Orders from the cart to the door."""
import time
from datetime import datetime, timezone

import pytest

from app.staff import set_role


@pytest.fixture
def world(client, new_user, db_path):
    """One restaurant with two dishes, a customer and a courier."""

    class World:
        def person(self, role, email=None):
            headers = new_user(email)
            if role != "customer":
                set_role(db_path, email, role)
            return headers

        def order(self, headers=None, items=None, **more):
            body = {"restaurant_id": self.place, "address": "5 Oak Road", "items": items or [(self.pizza, 2)]}
            body["items"] = [{"item_id": i, "quantity": q} for i, q in body["items"]]
            return client.post("/api/orders", headers=headers or self.customer, json={**body, **more})

        def coupon(self, **more):
            url = f"/api/restaurants/{self.place}/coupons"
            body = {"code": "TEN", "kind": "percent", "value": 10, **more}
            assert client.post(url, headers=self.owner, json=body).status_code == 201

        def step(self, order_id, name, headers=None):
            return client.post(f"/api/orders/{order_id}/{name}", headers=headers or self.owner)

        def ready_order(self, **more):
            order_id = self.order(**more).json()["id"]
            self.step(order_id, "accept")
            assert self.step(order_id, "ready").status_code == 200
            return order_id

        def deliver(self, order_id, name, headers=None):
            return client.post(f"/api/deliveries/{order_id}/{name}", headers=headers or self.courier)

    w = World()
    w.owner = w.person("restaurant", "luigi@example.com")
    w.customer, w.courier = w.person("customer"), w.person("courier", "carl@example.com")
    body = {"name": "Luigi", "opens": "00:00", "closes": "00:00", "min_order_cents": 1000, "delivery_fee_cents": 250}
    w.place = client.post("/api/restaurants", headers=w.owner, json=body).json()["id"]
    menu = f"/api/restaurants/{w.place}/menu"
    w.pizza = client.post(menu, headers=w.owner, json={"name": "Pizza", "price_cents": 1200}).json()["id"]
    w.cola = client.post(menu, headers=w.owner, json={"name": "Cola & ice", "price_cents": 300}).json()["id"]
    return w


def test_order_total(client, world):
    order = world.order(items=[(world.pizza, 2), (world.cola, 1), (world.pizza, 1)])
    assert order.status_code == 201
    data = order.json()
    assert (data["subtotal_cents"], data["total_cents"], data["status"]) == (3900, 4150, "placed")
    assert [(i["name"], i["quantity"]) for i in data["items"]] == [("Pizza", 3), ("Cola & ice", 1)]
    assert client.get("/api/orders", headers=world.customer).json() == [data]
    assert client.get(f"/api/orders/{data['id']}", headers=world.customer).json() == data


def test_bad_orders(client, world):
    assert world.order(items=[(world.cola, 1)]).status_code == 409
    assert world.order(items=[(world.pizza, 0)]).status_code == 422
    assert world.order(items=[(world.pizza, 30), (world.pizza, 30)]).status_code == 422
    assert world.order(items=[(99, 1)]).status_code == 404
    assert world.order(address="x").status_code == 422
    assert world.order(headers=world.owner).status_code == 409
    client.patch(f"/api/menu/{world.pizza}", headers=world.owner, json={"available": False})
    assert world.order().status_code == 409
    client.patch(f"/api/restaurants/{world.place}", headers=world.owner, json={"paused": True})
    assert world.order(items=[(world.cola, 9)]).status_code == 409


def test_orders_are_private(client, world):
    order_id = world.order().json()["id"]
    stranger = world.person("customer")
    assert client.get(f"/api/orders/{order_id}", headers=stranger).status_code == 404
    assert client.get("/api/orders", headers=stranger).json() == []
    assert world.step(order_id, "cancel", stranger).status_code == 404
    assert client.get(f"/api/orders/{order_id}").status_code == 401


def test_coupon_rules(client, world):
    world.coupon(min_order_cents=2000, max_uses=1)
    assert world.order(items=[(world.pizza, 1)], coupon="ten").status_code == 409
    assert world.order(coupon="NOPE").status_code == 409
    order = world.order(coupon="ten").json()
    assert (order["discount_cents"], order["total_cents"]) == (240, 2410)
    assert world.order(coupon="TEN").status_code == 409
    assert world.order(headers=world.person("customer"), coupon="TEN").status_code == 409
    world.step(order["id"], "cancel", world.customer)
    assert world.order(coupon="TEN").status_code == 201


def test_fixed_coupon_never_pays_the_delivery(world):
    world.coupon(code="BIG", kind="fixed", value=5000)
    order = world.order(coupon="BIG").json()
    assert (order["discount_cents"], order["total_cents"]) == (2400, 250)


def test_expired_coupon(world, monkeypatch):
    end = datetime.fromtimestamp(int(time.time()) + 3600, timezone.utc).isoformat()
    world.coupon(expires_at=end)
    later = int(time.time()) + 7200
    monkeypatch.setattr("app.clock.now", lambda: later)
    assert world.order(coupon="TEN").status_code == 409


def test_change_until_accepted(client, world):
    order_id = world.order().json()["id"]
    url = f"/api/orders/{order_id}/items"
    body = {"items": [{"item_id": world.pizza, "quantity": 1}, {"item_id": world.cola, "quantity": 2}]}
    changed = client.put(url, headers=world.customer, json=body)
    assert (changed.json()["subtotal_cents"], changed.json()["total_cents"]) == (1800, 2050)
    small = {"items": [{"item_id": world.cola, "quantity": 1}]}
    assert client.put(url, headers=world.customer, json=small).status_code == 409
    assert client.put(url, headers=world.person("customer"), json=body).status_code == 404
    world.step(order_id, "accept")
    assert client.put(url, headers=world.customer, json=body).status_code == 409
    assert world.step(order_id, "cancel", world.customer).status_code == 409


def test_kitchen(client, world):
    order_id = world.order(note="No onions").json()["id"]
    other = world.person("restaurant", "mario@example.com")
    url = f"/api/restaurants/{world.place}/orders"
    shown = client.get(url + "?status=placed", headers=world.owner)
    assert [(o["id"], o["note"], o["income_cents"]) for o in shown.json()] == [(order_id, "No onions", 2400)]
    assert "Oak Road" not in shown.text
    for headers in (other, world.customer, world.courier):
        assert client.get(url, headers=headers).status_code == 403
        assert world.step(order_id, "accept", headers).status_code == 403
    assert world.step(order_id, "ready").status_code == 409
    assert world.step(order_id, "reject").json()["status"] == "rejected"
    assert world.step(order_id, "accept").status_code == 409


def test_printed_ticket(client, world):
    order_id = world.order(items=[(world.pizza, 1), (world.cola, 2)], note="Ring twice").json()["id"]
    url = f"/api/orders/{order_id}/ticket"
    ticket = client.get(url, headers=world.owner)
    assert ticket.headers["content-type"].startswith("text/html")
    assert "2 x Cola &amp; ice" in ticket.text and "Ring twice" in ticket.text
    assert client.get(url, headers=world.customer).status_code == 403


def test_delivery(client, world):
    order_id = world.ready_order()
    shown = client.get("/api/deliveries/open", headers=world.courier).json()
    assert [(d["order_id"], d["address"]) for d in shown] == [(order_id, None)]
    assert client.get("/api/deliveries/open", headers=world.customer).status_code == 403
    assert world.deliver(order_id, "delivered").status_code in (404, 409)
    picked = world.deliver(order_id, "pick-up")
    assert (picked.json()["status"], picked.json()["address"]) == ("on_the_way", "5 Oak Road")
    assert world.deliver(order_id, "pick-up", world.person("courier", "cleo@example.com")).status_code == 409
    done = world.deliver(order_id, "delivered")
    assert (done.json()["status"], done.json()["address"]) == ("delivered", None)
    assert len(client.get("/api/deliveries", headers=world.courier).json()) == 1


def test_courier_carries_three_orders(world):
    ids = [world.ready_order() for _ in range(4)]
    assert [world.deliver(i, "pick-up").status_code for i in ids] == [200, 200, 200, 409]


def test_rating_and_sales(client, world):
    world.coupon()
    order_id = world.ready_order(coupon="TEN")
    url, body = f"/api/orders/{order_id}/rating", {"stars": 4, "comment": "Tasty"}
    assert client.post(url, headers=world.customer, json=body).status_code == 409
    world.deliver(order_id, "pick-up")
    world.deliver(order_id, "delivered")
    assert client.post(url, headers=world.courier, json=body).status_code == 404
    assert client.post(url, headers=world.customer, json={"stars": 6}).status_code == 422
    assert client.post(url, headers=world.customer, json=body).status_code == 201
    assert client.post(url, headers=world.customer, json=body).status_code == 409
    place = client.get(f"/api/restaurants/{world.place}").json()
    assert (place["rating"], place["rating_count"]) == (4.0, 1)
    ratings = client.get(f"/api/restaurants/{world.place}/ratings").json()
    assert [(r["stars"], r["comment"]) for r in ratings] == [(4, "Tasty")]
    world.order()
    sales = client.get(f"/api/restaurants/{world.place}/sales", headers=world.owner).json()
    assert (sales["orders"], sales["income_cents"], sales["discount_cents"]) == (1, 2160, 240)
    assert sales["best_sellers"] == [{"name": "Pizza", "sold": 2}]
    assert client.get(f"/api/restaurants/{world.place}/sales", headers=world.customer).status_code == 403
