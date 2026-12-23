"""Tasks, comments, search and the summary."""
import time
from datetime import datetime, timezone

import pytest


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * 3600), timezone.utc)
    return moment.isoformat()


@pytest.fixture
def crew(client, new_user):
    """A team with one person in each role."""

    class Crew:
        people, ids = {}, {}

    team = Crew()
    team.people, team.ids = {"owner": new_user("owner@example.com")}, {}
    team.id = client.post("/api/teams", headers=team.people["owner"], json={"name": "Crew"}).json()["id"]
    team.url = f"/api/teams/{team.id}"
    for name, role in (("admin", "admin"), ("ana", "member"), ("ben", "member"), ("guest", "guest")):
        email = f"{name}@example.com"
        team.people[name] = new_user(email)
        body = {"email": email, "role": role}
        invitation = client.post(team.url + "/invitations", headers=team.people["owner"], json=body).json()
        client.post(f"/api/invitations/{invitation['id']}/accept", headers=team.people[name])
    for member in client.get(team.url, headers=team.people["owner"]).json()["members"]:
        team.ids[member["email"].split("@")[0]] = member["id"]

    def add(who="ana", title="Paint", **more):
        return client.post(team.url + "/tasks", headers=team.people[who], json={"title": title, **more})

    def change(who, task_id, **body):
        return client.patch(f"/api/tasks/{task_id}", headers=team.people[who], json=body)

    team.add, team.change = add, change
    return team


def test_add_and_read(client, crew, new_user):
    task = crew.add(assignee_id=crew.ids["ben"], due_at=at(24), description="Blue")
    assert task.status_code == 201
    data = task.json()
    assert (data["status"], data["comments"]) == ("todo", 0)
    assert data["assignee"]["id"] == crew.ids["ben"]
    url = f"/api/tasks/{data['id']}"
    assert client.get(url, headers=crew.people["guest"]).json() == data
    assert client.get(url, headers=new_user()).status_code == 404
    assert crew.add("guest").status_code == 403
    assert crew.add(title="").status_code == 422
    assert crew.add(assignee_id=crew.ids["guest"]).status_code == 422
    assert crew.add(assignee_id=999).status_code == 422


def test_who_can_edit(crew, client, new_user):
    task_id = crew.add().json()["id"]
    assert crew.change("ana", task_id, title="Paint it").json()["title"] == "Paint it"
    assert crew.change("ben", task_id, title="X").status_code == 403
    assert crew.change("guest", task_id, title="X").status_code == 403
    assert crew.change("admin", task_id, assignee_id=crew.ids["ben"]).status_code == 200
    changed = crew.change("ben", task_id, status="doing").json()
    assert (changed["status"], changed["title"]) == ("doing", "Paint it")
    stranger = client.patch(f"/api/tasks/{task_id}", headers=new_user(), json={"title": "X"})
    assert stranger.status_code == 404


def test_clearing_fields(crew):
    task_id = crew.add(assignee_id=crew.ids["ana"], due_at=at(5)).json()["id"]
    kept = crew.change("ana", task_id, title="New").json()
    assert kept["due_at"] is not None and kept["assignee"] is not None
    cleared = crew.change("ana", task_id, assignee_id=None, due_at=None, title=None).json()
    assert (cleared["due_at"], cleared["assignee"], cleared["title"]) == (None, None, "New")


def test_waiting_tasks(crew):
    first = crew.add().json()["id"]
    second = crew.add(waits_for=first).json()["id"]
    assert crew.change("ana", first, waits_for=second).status_code == 422
    assert crew.change("ana", second, waits_for=second).status_code == 422
    assert crew.change("ana", second, status="done").status_code == 409
    assert crew.change("ana", first, status="done").status_code == 200
    assert crew.change("ana", second, status="done").status_code == 200
    assert crew.add(waits_for=999).status_code == 422


def test_lists(client, crew):
    crew.add(title="Late", due_at=at(-2))
    crew.add(title="Mine", assignee_id=crew.ids["ben"], due_at=at(9))
    crew.add(title="Free")

    def titles(query, who="ben"):
        rows = client.get(crew.url + "/tasks" + query, headers=crew.people[who]).json()
        return [row["title"] for row in rows]

    assert titles("") == ["Late", "Mine", "Free"]
    assert titles("?mine=true") == ["Mine"]
    assert titles("?overdue=true") == ["Late"]
    assert titles("?status=done") == []


def test_delete(client, crew):
    first = crew.add().json()["id"]
    second = crew.add(waits_for=first, assignee_id=crew.ids["ben"]).json()["id"]
    client.post(f"/api/tasks/{first}/comments", headers=crew.people["ben"], json={"text": "Hi"})
    remove = lambda who, task: client.delete(f"/api/tasks/{task}", headers=crew.people[who]).status_code
    assert (remove("ben", second), remove("guest", second)) == (403, 403)
    assert remove("ana", first) == 204
    url = f"/api/tasks/{second}"
    assert client.get(url, headers=crew.people["ana"]).json()["waits_for"] is None
    assert remove("admin", second) == 204


def test_removed_member_loses_tasks(client, crew):
    task_id = crew.add(assignee_id=crew.ids["ben"]).json()["id"]
    client.delete(f"{crew.url}/members/{crew.ids['ben']}", headers=crew.people["owner"])
    url = f"/api/tasks/{task_id}"
    assert client.get(url, headers=crew.people["ben"]).status_code == 404
    assert client.get(url, headers=crew.people["ana"]).json()["assignee"] is None


def test_comments(client, crew, new_user):
    task_id = crew.add().json()["id"]
    url = f"/api/tasks/{task_id}/comments"
    comment = client.post(url, headers=crew.people["guest"], json={"text": "Nice"}).json()
    assert client.get(url, headers=crew.people["ana"]).json() == [comment]
    assert client.get(url, headers=new_user()).status_code == 404
    one = f"/api/comments/{comment['id']}"
    assert client.patch(one, headers=crew.people["owner"], json={"text": "X"}).status_code == 403
    edited = client.patch(one, headers=crew.people["guest"], json={"text": "Very nice"}).json()
    assert edited["text"] == "Very nice" and edited["edited_at"]
    assert client.delete(one, headers=crew.people["ana"]).status_code == 403
    assert client.delete(one, headers=crew.people["admin"]).status_code == 204
    assert client.post(url, headers=crew.people["ana"], json={"text": " "}).status_code == 422


def test_search(client, crew, new_user):
    task_id = crew.add(title="Paint 100%", description="Use blue").json()["id"]
    client.post(f"/api/tasks/{task_id}/comments", headers=crew.people["ben"], json={"text": "Buy brushes"})
    find = lambda q, headers: client.get("/api/search", params={"q": q}, headers=headers)
    guest = crew.people["guest"]
    assert [t["title"] for t in find("BLUE", guest).json()["tasks"]] == ["Paint 100%"]
    assert [c["text"] for c in find("brush", guest).json()["comments"]] == ["Buy brushes"]
    assert len(find("0%", guest).json()["tasks"]) == 1
    assert find("%%", guest).json() == {"tasks": [], "comments": []}
    assert find("blue", new_user()).json()["tasks"] == []
    assert find("x", guest).status_code == 422


def test_summary(client, crew):
    crew.add(assignee_id=crew.ids["ben"], due_at=at(-1))
    crew.add(assignee_id=crew.ids["ben"], due_at=at(5))
    done = crew.add(assignee_id=crew.ids["ana"]).json()["id"]
    crew.change("ana", done, status="done")
    summary = client.get(crew.url + "/summary", headers=crew.people["guest"]).json()
    assert (summary["total"], summary["todo"], summary["done"], summary["overdue"]) == (3, 2, 1, 1)
    work = {w["id"]: w["open_tasks"] for w in summary["workload"]}
    assert (work[crew.ids["ben"]], work[crew.ids["ana"]]) == (2, 0)
    assert crew.ids["guest"] not in work
