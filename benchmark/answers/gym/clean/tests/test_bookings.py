"""Memberships, bookings, the waiting list and fees."""
import time
from datetime import datetime, timezone

import pytest

from app.staff import set_role

HOUR = 3600
DAY = 24 * HOUR


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * HOUR), timezone.utc)
    return moment.isoformat()


@pytest.fixture
def add_class(client, new_user, db_path):
    trainer = new_user("trainer@example.com")
    set_role(db_path, "trainer@example.com", "trainer")

    def make(hours=48, **more):
        body = {"title": "Yoga", "room": "studio", "starts_at": at(hours), "minutes": 60, "capacity": 5}
        response = client.post("/api/classes", headers=trainer, json={**body, **more})
        assert response.status_code == 201
        return response.json()["id"]

    make.trainer = trainer
    return make


@pytest.fixture
def member(client, new_user):
    def make(plan="basic"):
        headers = new_user()
        bought = client.post("/api/memberships", headers=headers, json={"plan": plan})
        assert bought.status_code == 201
        return headers

    return make


def book(client, headers, class_id):
    return client.post("/api/bookings", headers=headers, json={"class_id": class_id})


def cancel(client, headers, booking):
    return client.delete(f"/api/bookings/{booking['id']}", headers=headers)


def seconds(text):
    return datetime.fromisoformat(text).timestamp()


def test_plans_and_renewal(client, new_user):
    assert [p["plan"] for p in client.get("/api/plans").json()] == ["basic", "plus"]
    headers = new_user()
    first = client.post("/api/memberships", headers=headers, json={"plan": "basic"}).json()
    assert seconds(first["ends_at"]) - seconds(first["starts_at"]) == 30 * DAY
    assert client.post("/api/memberships", headers=headers, json={"plan": "plus"}).status_code == 409
    second = client.post("/api/memberships", headers=headers, json={"plan": "basic"}).json()
    assert second["starts_at"] == first["ends_at"]
    client.post("/api/memberships", headers=headers, json={"plan": "basic"})
    assert client.post("/api/memberships", headers=headers, json={"plan": "basic"}).status_code == 409
    assert len(client.get("/api/memberships", headers=headers).json()) == 3
    assert client.post("/api/memberships", headers=headers, json={"plan": "gold"}).status_code == 422


def test_booking_needs_a_membership_for_that_day(client, new_user, add_class, member):
    soon, late = add_class(), add_class(hours=40 * 24)
    assert book(client, new_user(), soon).status_code == 403
    headers = member()
    assert book(client, headers, late).status_code == 403
    booked = book(client, headers, soon)
    assert booked.status_code == 201
    assert (booked.json()["status"], booked.json()["waiting_position"]) == ("booked", None)
    client.post("/api/memberships", headers=headers, json={"plan": "basic"})
    assert book(client, headers, late).status_code == 201


def test_booked_places_are_not_free(client, add_class, member):
    class_id = add_class()
    book(client, member(), class_id)
    book(client, member(), class_id)
    assert client.get(f"/api/classes/{class_id}").json()["free_places"] == 3


def test_same_time_and_limits(client, add_class, member):
    headers = member("basic")
    first = add_class()
    assert book(client, headers, first).status_code == 201
    assert book(client, headers, first).status_code == 409
    for hours in (72, 96):
        assert book(client, headers, add_class(hours=hours)).status_code == 201
    assert book(client, headers, add_class(hours=120)).status_code == 409
    assert book(client, headers, 999).status_code == 404


def test_waiting_list_moves_up(client, add_class, member):
    class_id = add_class(capacity=1)
    first, second, third = member(), member(), member()
    booking = book(client, first, class_id).json()
    assert book(client, second, class_id).json()["waiting_position"] == 1
    assert book(client, third, class_id).json()["waiting_position"] == 2
    assert client.get(f"/api/classes/{class_id}").json()["waiting"] == 2
    assert cancel(client, first, booking).json()["fee_cents"] == 0
    assert client.get("/api/bookings", headers=second).json()[0]["status"] == "booked"
    assert client.get("/api/bookings", headers=third).json()[0]["waiting_position"] == 1


def test_more_places_move_people_up(client, add_class, member):
    class_id = add_class(capacity=1)
    people = [member() for _ in range(4)]
    for headers in people:
        book(client, headers, class_id)
    url = f"/api/classes/{class_id}"
    client.patch(url, headers=add_class.trainer, json={"capacity": 3})
    states = [client.get("/api/bookings", headers=h).json()[0]["status"] for h in people]
    assert states == ["booked", "booked", "booked", "waiting"]
    assert client.patch(url, headers=add_class.trainer, json={"capacity": 2}).status_code == 409


def test_late_cancellation_costs_money(client, add_class, member, new_user, db_path):
    headers = member()
    for hours in (3, 6):
        booking = book(client, headers, add_class(hours=hours)).json()
        assert cancel(client, headers, booking).json()["fee_cents"] == 500
    assert cancel(client, headers, booking).status_code == 409
    owed = client.get("/api/fees", headers=headers).json()
    assert (owed["unpaid_cents"], len(owed["fees"])) == (1000, 2)
    late = add_class(hours=48)
    assert book(client, headers, late).status_code == 409
    manager = new_user("boss@example.com")
    set_role(db_path, "boss@example.com", "manager")
    member_id = client.get("/api/me", headers=headers).json()["id"]
    url = f"/api/members/{member_id}/fees/pay"
    assert client.post(url, headers=headers).status_code == 403
    assert client.post(url, headers=manager).json() == {"paid_cents": 1000}
    assert book(client, headers, late).status_code == 201


def test_leaving_the_waiting_list_is_free(client, add_class, member):
    class_id = add_class(hours=5, capacity=1)
    book(client, member(), class_id)
    headers = member()
    waiting = book(client, headers, class_id).json()
    left = cancel(client, headers, waiting)
    assert (left.json()["status"], left.json()["fee_cents"]) == ("cancelled", 0)


def test_gym_cancels_a_class(client, add_class, member):
    class_id = add_class(hours=3)
    headers = member()
    book(client, headers, class_id)
    assert client.delete(f"/api/classes/{class_id}", headers=add_class.trainer).status_code == 204
    assert client.get("/api/bookings", headers=headers).json()[0]["status"] == "cancelled"
    assert client.get("/api/fees", headers=headers).json()["unpaid_cents"] == 0
    assert book(client, headers, class_id).status_code == 409


def test_bookings_are_private(client, add_class, member):
    owner, stranger = member(), member()
    booking = book(client, owner, add_class()).json()
    assert client.get("/api/bookings", headers=stranger).json() == []
    assert cancel(client, stranger, booking).status_code == 404
    assert client.get("/api/bookings").status_code == 401


def test_started_classes_are_closed(client, add_class, member, monkeypatch):
    headers = member()
    class_id = add_class()
    booking = book(client, headers, class_id).json()
    later = int(time.time()) + 49 * HOUR
    monkeypatch.setattr("app.clock.now", lambda: later)
    assert cancel(client, headers, booking).status_code == 409
    assert book(client, member(), class_id).status_code == 409
    assert client.get("/api/classes").json() == []
