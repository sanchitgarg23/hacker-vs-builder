"""The timetable and what trainers and managers do with it."""
import time
from datetime import datetime, timezone

import pytest

from app.staff import set_role

HOUR = 3600


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * HOUR), timezone.utc)
    return moment.isoformat()


@pytest.fixture
def staff(new_user, db_path):
    def make(role, email):
        headers = new_user(email)
        set_role(db_path, email, role)
        return headers

    return make


@pytest.fixture
def trainer(staff):
    return staff("trainer", "trainer@example.com")


def add_class(client, headers, hours=48, **more):
    body = {"title": "Yoga", "room": "studio", "starts_at": at(hours), "minutes": 60, "capacity": 5}
    return client.post("/api/classes", headers=headers, json={**body, **more})


def member(client, new_user, email=None):
    headers = new_user(email)
    client.post("/api/memberships", headers=headers, json={"plan": "plus"})
    return headers


def test_page_is_served(client):
    assert "Northside Gym" in client.get("/").text


def test_trainer_adds_a_class(client, trainer):
    added = add_class(client, trainer)
    assert added.status_code == 201
    shown = client.get("/api/classes").json()
    assert [c["title"] for c in shown] == ["Yoga"]
    assert (shown[0]["free_places"], shown[0]["waiting"], shown[0]["status"]) == (5, 0, "open")
    assert client.get(f"/api/classes/{added.json()['id']}").json()["capacity"] == 5
    assert client.get("/api/classes/999").status_code == 404


def test_only_trainers_add_classes(client, new_user, staff):
    assert add_class(client, new_user()).status_code == 403
    assert add_class(client, {}).status_code == 401


def test_bad_classes_are_refused(client, trainer):
    assert add_class(client, trainer, hours=-1).status_code == 422
    assert add_class(client, trainer, hours=24 * 400).status_code == 422
    assert add_class(client, trainer, capacity=0).status_code == 422
    assert add_class(client, trainer, room="roof").status_code == 422


def test_rooms_and_trainers_are_busy_once(client, trainer, staff):
    other = staff("trainer", "other@example.com")
    assert add_class(client, trainer).status_code == 201
    assert add_class(client, other, hours=48.5).status_code == 409
    assert add_class(client, trainer, hours=48.5, room="pool").status_code == 409
    assert add_class(client, other, hours=48.5, room="pool").status_code == 201
    assert add_class(client, trainer, hours=49.01).status_code == 201


def test_timetable_filters(client, trainer):
    add_class(client, trainer, hours=48)
    add_class(client, trainer, hours=96, room="spin", title="Spin")
    day = at(96)[:10]
    assert [c["title"] for c in client.get(f"/api/classes?day={day}").json()] == ["Spin"]
    assert [c["title"] for c in client.get("/api/classes?room=studio").json()] == ["Yoga"]


def test_trainer_changes_and_cancels_own_class(client, trainer, staff, new_user):
    class_id = add_class(client, trainer).json()["id"]
    url = f"/api/classes/{class_id}"
    changed = client.patch(url, headers=trainer, json={"title": "Slow yoga", "capacity": 2})
    assert (changed.json()["title"], changed.json()["capacity"]) == ("Slow yoga", 2)
    other = staff("trainer", "other@example.com")
    for headers in (other, new_user()):
        assert client.patch(url, headers=headers, json={"title": "X"}).status_code == 403
        assert client.delete(url, headers=headers).status_code == 403
    assert client.delete(url, headers=trainer).status_code == 204
    assert client.get("/api/classes").json() == []
    assert client.patch(url, headers=trainer, json={"title": "X"}).status_code == 409


def test_manager_runs_every_class(client, trainer, staff):
    manager = staff("manager", "boss@example.com")
    url = f"/api/classes/{add_class(client, trainer).json()['id']}"
    assert client.patch(url, headers=manager, json={"title": "Power yoga"}).status_code == 200
    assert client.get(url + "/roster", headers=manager).status_code == 200
    assert client.delete(url, headers=manager).status_code == 204


def test_roster_shows_details_to_the_trainer(client, trainer, new_user):
    class_id = add_class(client, trainer).json()["id"]
    guest = member(client, new_user, "mia@example.com")
    client.patch("/api/me", headers=guest, json={"name": "Mia", "health_notes": "Asthma"})
    client.post("/api/bookings", headers=guest, json={"class_id": class_id})
    url = f"/api/classes/{class_id}/roster"
    roster = client.get(url, headers=trainer).json()
    assert [(r["status"], r["member"]["name"]) for r in roster] == [("booked", "Mia")]
    assert roster[0]["member"]["health_notes"] == "Asthma"
    assert client.get(url, headers=guest).status_code == 403


def test_attendance_after_the_start(client, trainer, new_user, monkeypatch):
    class_id = add_class(client, trainer).json()["id"]
    guest = member(client, new_user)
    booking = client.post("/api/bookings", headers=guest, json={"class_id": class_id}).json()
    url, body = f"/api/classes/{class_id}/attendance", {"booking_id": booking["id"], "attended": True}
    assert client.post(url, headers=trainer, json=body).status_code == 409
    later = int(time.time()) + 49 * HOUR
    monkeypatch.setattr("app.clock.now", lambda: later)
    assert client.post(url, headers=guest, json=body).status_code == 403
    assert client.post(url, headers=trainer, json=body).json()["status"] == "attended"
    assert client.get("/api/bookings", headers=guest).json()[0]["status"] == "attended"
    assert client.post(url, headers=trainer, json={**body, "booking_id": 99}).status_code == 404


def test_reports_are_for_managers(client, trainer, staff, new_user):
    manager = staff("manager", "boss@example.com")
    member(client, new_user, "mia@example.com")
    month = at(0)[:7]
    report = client.get(f"/api/reports/{month}", headers=manager).json()
    assert (report["memberships_sold"], report["membership_income_cents"]) == (1, 6900)
    assert client.get("/api/reports/2026-13", headers=manager).status_code == 422
    found = client.get("/api/members?q=MIA", headers=manager).json()
    assert [(m["email"], m["plan"]) for m in found] == [("mia@example.com", "plus")]
    assert client.get("/api/members?q=%25", headers=manager).json() == []
    for headers in (trainer, new_user()):
        assert client.get("/api/members", headers=headers).status_code == 403
        assert client.get(f"/api/reports/{month}", headers=headers).status_code == 403
