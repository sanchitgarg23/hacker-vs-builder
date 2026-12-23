"""Accounts, events, ticket types and door staff."""
import time
from datetime import datetime, timezone


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * 3600), timezone.utc)
    return moment.isoformat()


def add_event(client, headers, hours=72, **more):
    body = {"title": "Jazz Night", "venue": "Blue Hall", "starts_at": at(hours), **more}
    return client.post("/api/events", headers=headers, json=body)


def add_type(client, headers, event_id, **more):
    body = {"name": "Standing", "price_cents": 2000, "quantity": 10, **more}
    return client.post(f"/api/events/{event_id}/ticket-types", headers=headers, json=body)


def published(client, headers, **more):
    event_id = add_event(client, headers, **more).json()["id"]
    add_type(client, headers, event_id)
    assert client.post(f"/api/events/{event_id}/publish", headers=headers).status_code == 200
    return event_id


def test_accounts(client):
    user = {"email": "ana@example.com", "password": "correct horse"}
    assert client.post("/api/signup", json=user).status_code == 201
    assert client.post("/api/signup", json=user).status_code == 409
    headers = {"Authorization": "Bearer " + client.post("/api/login", json=user).json()["token"]}
    assert client.get("/api/tickets", headers=headers).json() == []
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.get("/api/tickets", headers=headers).status_code == 401
    assert client.post("/api/login", json={**user, "password": "wrong horse"}).status_code == 401


def test_page_is_served(client):
    assert "Front Row Tickets" in client.get("/").text


def test_draft_then_published(client, new_user):
    organizer = new_user()
    event_id = add_event(client, organizer).json()["id"]
    url = f"/api/events/{event_id}"
    assert client.get("/api/events").json() == []
    assert client.get(url).status_code == 404
    assert [e["status"] for e in client.get("/api/my/events", headers=organizer).json()] == ["draft"]
    assert client.post(url + "/publish", headers=organizer).status_code == 409
    assert add_type(client, organizer, event_id).status_code == 201
    assert client.post(url + "/publish", headers=organizer).json()["status"] == "published"
    assert client.post(url + "/publish", headers=organizer).status_code == 409
    assert [e["title"] for e in client.get("/api/events").json()] == ["Jazz Night"]
    assert client.get(url).json()["ticket_types"][0]["left"] == 10


def test_search(client, new_user):
    organizer = new_user()
    published(client, organizer)
    published(client, organizer, title="Rock Day", venue="Arena")
    titles = lambda q: [e["title"] for e in client.get("/api/events", params={"q": q}).json()]
    assert titles("jazz") == ["Jazz Night"]
    assert titles("aren") == ["Rock Day"]
    assert titles("opera") == []
    assert len(titles("")) == 2


def test_bad_events(client, new_user):
    organizer = new_user()
    assert add_event(client, organizer, hours=-1).status_code == 422
    assert add_event(client, organizer, title="").status_code == 422
    assert add_event(client, {}).status_code == 401
    event_id = add_event(client, organizer).json()["id"]
    assert add_type(client, organizer, event_id, price_cents=-1).status_code == 422
    assert add_type(client, organizer, event_id, quantity=0).status_code == 422
    assert add_type(client, organizer, event_id, sales_end=at(80)).status_code == 422
    assert add_type(client, organizer, 99).status_code == 404


def test_only_the_organizer_changes_an_event(client, new_user):
    organizer, stranger = new_user(), new_user()
    event_id = published(client, organizer)
    url = f"/api/events/{event_id}"
    kind = client.get(url).json()["ticket_types"][0]["id"]
    assert client.patch(url, headers=stranger, json={"title": "X"}).status_code == 404
    assert client.post(url + "/cancel", headers=stranger).status_code == 404
    assert client.get(url + "/sales", headers=stranger).status_code == 404
    assert client.get(url + "/staff", headers=stranger).status_code == 404
    assert add_type(client, stranger, event_id).status_code == 404
    change = client.patch(f"/api/ticket-types/{kind}", headers=stranger, json={"price_cents": 1})
    assert change.status_code == 404
    renamed = client.patch(url, headers=organizer, json={"title": "Late Jazz"}).json()
    assert (renamed["title"], renamed["venue"]) == ("Late Jazz", "Blue Hall")
    changed = client.patch(f"/api/ticket-types/{kind}", headers=organizer, json={"quantity": 3})
    assert (changed.json()["left"], changed.json()["price_cents"]) == (3, 2000)


def test_door_staff(client, new_user):
    organizer = new_user()
    helper = new_user("helper@example.com")
    url = f"/api/events/{published(client, organizer)}"
    assert client.get(url + "/door", headers=helper).status_code == 403
    added = client.post(url + "/staff", headers=organizer, json={"email": "Helper@example.com"})
    assert added.status_code == 201
    assert client.post(url + "/staff", headers=organizer, json={"email": "no@example.com"}).status_code == 404
    assert client.get(url + "/door", headers=helper).json()["expected"] == 0
    assert len(client.get(url + "/staff", headers=organizer).json()) == 1
    assert client.delete(f"{url}/staff/{added.json()['id']}", headers=organizer).status_code == 204
    assert client.get(url + "/door", headers=helper).status_code == 403
