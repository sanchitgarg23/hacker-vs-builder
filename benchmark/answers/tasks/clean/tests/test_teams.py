"""Accounts, teams, roles and invitations."""
import pytest


@pytest.fixture
def team(client, new_user):
    """A team with an owner, and a way to add people."""

    class Team:
        def __init__(self):
            self.owner = new_user()
            self.id = client.post("/api/teams", headers=self.owner, json={"name": "Crew"}).json()["id"]
            self.url = f"/api/teams/{self.id}"
            self.count = 0

        def invite(self, email, role="member", headers=None):
            body = {"email": email, "role": role}
            return client.post(self.url + "/invitations", headers=headers or self.owner, json=body)

        def add(self, role="member"):
            self.count += 1
            email = f"{role}{self.count}-{self.id}@example.com"
            headers = new_user(email)
            invitation = self.invite(email, role).json()["id"]
            joined = client.post(f"/api/invitations/{invitation}/accept", headers=headers)
            assert joined.status_code == 200
            return headers, self.members()[email]["id"]

        def members(self):
            people = client.get(self.url, headers=self.owner).json()["members"]
            return {m["email"]: m for m in people}

        def set_role(self, headers, user_id, role):
            return client.patch(f"{self.url}/members/{user_id}", headers=headers, json={"role": role})

        def remove(self, headers, user_id):
            return client.delete(f"{self.url}/members/{user_id}", headers=headers)

    return Team


def test_accounts(client):
    user = {"email": "ana@example.com", "password": "correct horse"}
    assert client.post("/api/signup", json=user).status_code == 201
    assert client.post("/api/signup", json=user).status_code == 409
    headers = {"Authorization": "Bearer " + client.post("/api/login", json=user).json()["token"]}
    assert client.get("/api/teams", headers=headers).json() == []
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.get("/api/teams", headers=headers).status_code == 401
    assert client.post("/api/login", json={**user, "password": "wrong horse"}).status_code == 401


def test_page_is_served(client):
    assert "Team Tasks" in client.get("/").text


def test_team_is_private(client, new_user, team):
    crew, stranger = team(), new_user()
    assert [t["my_role"] for t in client.get("/api/teams", headers=crew.owner).json()] == ["owner"]
    assert client.get("/api/teams", headers=stranger).json() == []
    for path in ("", "/tasks", "/summary", "/activity", "/invitations"):
        assert client.get(crew.url + path, headers=stranger).status_code == 404
    assert client.patch(crew.url, headers=stranger, json={"name": "X"}).status_code == 404
    assert client.post("/api/teams", headers=stranger, json={"name": " "}).status_code == 422


def test_invitations(client, new_user, team):
    crew = team()
    invited, stranger = new_user("ivy@example.com"), new_user()
    invitation = crew.invite("Ivy@example.com").json()
    assert crew.invite("ivy@example.com").status_code == 409
    assert [i["team"]["name"] for i in client.get("/api/invitations", headers=invited).json()] == ["Crew"]
    url = f"/api/invitations/{invitation['id']}"
    assert client.post(url + "/accept", headers=stranger).status_code == 404
    assert client.post(url + "/accept", headers=invited).json()["my_role"] == "member"
    assert client.post(url + "/accept", headers=invited).status_code == 409
    assert crew.invite("ivy@example.com").status_code == 409
    assert client.get("/api/invitations", headers=invited).json() == []


def test_declined_and_taken_back(client, new_user, team):
    crew, invited = team(), new_user("ivy@example.com")
    first = crew.invite("ivy@example.com").json()["id"]
    assert client.post(f"/api/invitations/{first}/decline", headers=invited).status_code == 204
    second = crew.invite("ivy@example.com").json()["id"]
    assert len(client.get(crew.url + "/invitations", headers=crew.owner).json()) == 1
    assert client.delete(f"{crew.url}/invitations/{second}", headers=crew.owner).status_code == 204
    assert client.post(f"/api/invitations/{second}/accept", headers=invited).status_code == 409


def test_who_can_invite(team):
    crew = team()
    admin, _ = crew.add("admin")
    member, _ = crew.add("member")
    assert crew.invite("a@example.com", "member", admin).status_code == 201
    assert crew.invite("b@example.com", "admin", admin).status_code == 403
    assert crew.invite("c@example.com", "guest", member).status_code == 403


def test_roles(client, team):
    crew = team()
    admin, admin_id = crew.add("admin")
    member, member_id = crew.add("member")
    assert crew.set_role(member, member_id, "admin").status_code == 403
    assert crew.set_role(admin, member_id, "admin").status_code == 403
    assert crew.set_role(admin, member_id, "guest").status_code == 200
    owner_id = next(m["id"] for m in crew.members().values() if m["role"] == "owner")
    assert crew.set_role(admin, owner_id, "member").status_code == 409
    assert crew.set_role(crew.owner, admin_id, "member").status_code == 200
    assert client.patch(crew.url, headers=admin, json={"name": "Mine"}).status_code == 403
    assert client.patch(crew.url, headers=crew.owner, json={"name": "Ours"}).json()["name"] == "Ours"


def test_removing_and_leaving(client, team):
    crew = team()
    admin, admin_id = crew.add("admin")
    member, member_id = crew.add("member")
    other, other_id = crew.add("admin")
    assert crew.remove(member, admin_id).status_code == 403
    assert crew.remove(admin, other_id).status_code == 403
    assert crew.remove(admin, member_id).status_code == 204
    assert client.get(crew.url, headers=member).status_code == 404
    assert crew.remove(other, other_id).status_code == 204
    owner_id = next(m["id"] for m in crew.members().values() if m["role"] == "owner")
    assert crew.remove(crew.owner, owner_id).status_code == 409
    assert crew.remove(crew.owner, admin_id).status_code == 204


def test_new_owner(client, team):
    crew = team()
    member, member_id = crew.add("member")
    _, guest_id = crew.add("guest")
    url = crew.url + "/owner"
    assert client.post(url, headers=member, json={"user_id": member_id}).status_code == 403
    assert client.post(url, headers=crew.owner, json={"user_id": guest_id}).status_code == 409
    people = client.post(url, headers=crew.owner, json={"user_id": member_id}).json()
    assert sorted(p["role"] for p in people) == ["admin", "guest", "owner"]
    assert client.get("/api/teams", headers=member).json()[0]["my_role"] == "owner"


def test_activity(client, team):
    crew = team()
    crew.add("member")
    actions = [a["action"] for a in client.get(crew.url + "/activity", headers=crew.owner).json()]
    assert actions == ["joined the team", "invited somebody", "created the team"]
