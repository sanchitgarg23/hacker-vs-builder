"""Buying, transferring, returning and using tickets."""
import time
from datetime import datetime, timezone

import pytest


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * 3600), timezone.utc)
    return moment.isoformat()


@pytest.fixture
def show(client, new_user):
    """A published event with two ticket types."""

    class Show:
        def __init__(self, hours=72):
            self.organizer = new_user()
            body = {"title": "Jazz Night", "venue": "Blue Hall", "starts_at": at(hours)}
            self.id = client.post("/api/events", headers=self.organizer, json=body).json()["id"]
            self.url = f"/api/events/{self.id}"
            self.standing = self.add_type(name="Standing", price_cents=2000, quantity=5, max_per_person=4)
            self.seat = self.add_type(name="Seat", price_cents=3500, quantity=2)
            assert client.post(self.url + "/publish", headers=self.organizer).status_code == 200

        def add_type(self, **body):
            return client.post(self.url + "/ticket-types", headers=self.organizer, json=body).json()["id"]

        def buy(self, headers, *items):
            lines = [{"ticket_type_id": kind, "quantity": n} for kind, n in items or [(self.standing, 1)]]
            return client.post("/api/orders", headers=headers, json={"event_id": self.id, "items": lines})

        def left(self, kind):
            types = client.get(self.url).json()["ticket_types"]
            return {t["id"]: t["left"] for t in types}[kind]

        def check_in(self, code, headers=None):
            return client.post(self.url + "/check-in", headers=headers or self.organizer, json={"code": code})

    return Show


def mine(client, headers):
    return client.get("/api/tickets", headers=headers).json()


def send(client, headers, ticket_id, email):
    return client.post(f"/api/tickets/{ticket_id}/transfer", headers=headers, json={"email": email})


def answer(client, headers, transfer_id, word):
    return client.post(f"/api/transfers/{transfer_id}/{word}", headers=headers)


def test_buying(client, new_user, show):
    jazz, buyer = show(), new_user()
    order = jazz.buy(buyer, (jazz.standing, 2), (jazz.seat, 1))
    assert (order.status_code, order.json()["total_cents"]) == (201, 7500)
    assert [(i["name"], i["quantity"]) for i in order.json()["items"]] == [("Standing", 2), ("Seat", 1)]
    tickets = mine(client, buyer)
    assert len({t["code"] for t in tickets}) == 3
    assert {t["status"] for t in tickets} == {"valid"}
    assert (jazz.left(jazz.standing), jazz.left(jazz.seat)) == (3, 1)
    assert client.get("/api/orders", headers=buyer).json() == [order.json()]


def test_bad_orders(client, new_user, show):
    jazz, other, buyer = show(), show(), new_user()
    assert jazz.buy(buyer, (jazz.seat, 3)).status_code == 409
    assert jazz.buy(buyer, (jazz.standing, 5)).status_code == 409
    assert jazz.buy(buyer, (jazz.standing, 3), (jazz.standing, 2)).status_code == 409
    assert jazz.buy(buyer, (jazz.standing, 0)).status_code == 422
    assert jazz.buy(buyer, (other.standing, 1)).status_code == 404
    assert jazz.buy({}).status_code == 401
    assert mine(client, buyer) == []
    assert jazz.left(jazz.standing) == 5


def test_sales_end(client, new_user, show, monkeypatch):
    jazz = show()
    early = jazz.add_type(name="Early", price_cents=1000, quantity=5, sales_end=at(1))
    later = int(time.time()) + 7200
    monkeypatch.setattr("app.clock.now", lambda: later)
    buyer = new_user()
    assert jazz.buy(buyer, (early, 1)).status_code == 409
    assert jazz.buy(buyer).status_code == 201


def test_tickets_are_private(client, new_user, show):
    jazz, buyer, stranger = show(), new_user(), new_user()
    jazz.buy(buyer)
    ticket = mine(client, buyer)[0]
    url = f"/api/tickets/{ticket['id']}"
    assert client.get(url, headers=buyer).json() == ticket
    assert client.get(url, headers=stranger).status_code == 404
    assert client.post(url + "/refund", headers=stranger).status_code == 404
    assert send(client, stranger, ticket["id"], "x@example.com").status_code == 404


def test_transfer_accepted(client, new_user, show):
    jazz, buyer, friend = show(hours=2), new_user(), new_user("friend@example.com")
    jazz.buy(buyer)
    ticket = mine(client, buyer)[0]
    assert send(client, buyer, ticket["id"], "nobody@example.com").status_code == 404
    transfer = send(client, buyer, ticket["id"], "friend@example.com").json()
    assert jazz.check_in(ticket["code"]).status_code == 409
    assert send(client, buyer, ticket["id"], "friend@example.com").status_code == 409
    waiting = client.get("/api/transfers", headers=friend).json()
    assert [t["id"] for t in waiting["received"]] == [transfer["id"]]
    assert ticket["code"] not in str(waiting)
    assert answer(client, buyer, transfer["id"], "accept").status_code == 404
    assert answer(client, friend, transfer["id"], "accept").json()["status"] == "accepted"
    assert mine(client, buyer) == []
    new_ticket = mine(client, friend)[0]
    assert new_ticket["code"] != ticket["code"]
    assert jazz.check_in(ticket["code"]).status_code == 404
    assert jazz.check_in(new_ticket["code"]).status_code == 200


def test_transfer_declined_or_withdrawn(client, new_user, show):
    jazz, buyer, friend = show(), new_user(), new_user("friend@example.com")
    jazz.buy(buyer)
    ticket_id = mine(client, buyer)[0]["id"]
    for person, word in ((friend, "decline"), (buyer, "withdraw")):
        transfer = send(client, buyer, ticket_id, "friend@example.com").json()
        assert answer(client, person, transfer["id"], word).status_code == 200
        assert answer(client, friend, transfer["id"], "accept").status_code == 409
        assert mine(client, buyer)[0]["status"] == "valid"


def test_refund(client, new_user, show):
    jazz, buyer, friend = show(), new_user(), new_user("friend@example.com")
    jazz.buy(buyer, (jazz.standing, 2))
    first, second = mine(client, buyer)
    back = client.post(f"/api/tickets/{first['id']}/refund", headers=buyer)
    assert back.json() == {"ticket_id": first["id"], "refund_cents": 2000}
    assert client.post(f"/api/tickets/{first['id']}/refund", headers=buyer).status_code == 409
    assert jazz.left(jazz.standing) == 4
    assert [r["cents"] for r in client.get("/api/refunds", headers=buyer).json()] == [2000]
    transfer = send(client, buyer, second["id"], "friend@example.com").json()
    answer(client, friend, transfer["id"], "accept")
    assert client.post(f"/api/tickets/{second['id']}/refund", headers=friend).status_code == 409


def test_no_refund_on_the_last_day(client, new_user, show):
    jazz, buyer = show(hours=23), new_user()
    jazz.buy(buyer)
    ticket_id = mine(client, buyer)[0]["id"]
    assert client.post(f"/api/tickets/{ticket_id}/refund", headers=buyer).status_code == 409


def test_cancelled_event_pays_everybody_back(client, new_user, show):
    jazz, buyer, friend = show(hours=5), new_user(), new_user("friend@example.com")
    jazz.buy(buyer, (jazz.standing, 1), (jazz.seat, 2))
    for ticket, accept in zip(mine(client, buyer), (True, False)):
        transfer = send(client, buyer, ticket["id"], "friend@example.com").json()
        if accept:
            answer(client, friend, transfer["id"], "accept")
    assert client.post(jazz.url + "/cancel", headers=jazz.organizer).json()["status"] == "cancelled"
    assert sum(r["cents"] for r in client.get("/api/refunds", headers=buyer).json()) == 9000
    assert client.get("/api/refunds", headers=friend).json() == []
    assert answer(client, friend, transfer["id"], "accept").status_code == 409
    assert {t["status"] for t in mine(client, buyer) + mine(client, friend)} == {"refunded"}
    assert jazz.buy(buyer).status_code == 409
    assert client.get("/api/events").json() == []


def test_check_in_once(client, new_user, show):
    jazz, buyer = show(hours=2), new_user()
    jazz.buy(buyer)
    ticket = mine(client, buyer)[0]
    assert jazz.check_in(ticket["code"], buyer).status_code == 403
    assert jazz.check_in("WRONG").status_code == 404
    assert jazz.check_in(ticket["code"].lower()).json()["type"] == "Standing"
    assert jazz.check_in(ticket["code"]).status_code == 409
    door = client.get(jazz.url + "/door", headers=jazz.organizer).json()
    assert (door["inside"], door["expected"]) == (1, 0)


def test_doors_open_three_hours_before(client, new_user, show):
    jazz, buyer = show(hours=4), new_user()
    jazz.buy(buyer)
    assert jazz.check_in(mine(client, buyer)[0]["code"]).status_code == 409


def test_sales_numbers(client, new_user, show):
    jazz, buyer = show(), new_user()
    jazz.buy(buyer, (jazz.standing, 3), (jazz.seat, 1))
    client.post(f"/api/tickets/{mine(client, buyer)[0]['id']}/refund", headers=buyer)
    sales = client.get(jazz.url + "/sales", headers=jazz.organizer).json()
    assert (sales["sold"], sales["income_cents"]) == (3, 7500)
    standing = sales["ticket_types"][0]
    assert (standing["sold"], standing["refunded"], standing["used"]) == (2, 1, 0)
