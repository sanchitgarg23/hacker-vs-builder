import time
from datetime import datetime, timezone


def at(hours):
    moment = datetime.fromtimestamp(int(time.time()) + int(hours * 3600), timezone.utc)
    return moment.isoformat()


def ok(response):
    if response.status_code >= 300:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text[:200]}")
    return response.json() if response.content else None


class Team:
    def __init__(self, client, new_user, name="Crew"):
        self.client, self.new_user = client, new_user
        self.owner = new_user()
        self.id = ok(client.post("/api/teams", headers=self.owner, json={"name": name}))["id"]
        self.url = f"/api/teams/{self.id}"

    def invite(self, email, role="member"):
        return ok(self.client.post(self.url + "/invitations", headers=self.owner, json={"email": email, "role": role}))["id"]

    def add(self, email, role="member"):
        headers, invitation = self.new_user(email), self.invite(email, role)
        ok(self.client.post(f"/api/invitations/{invitation}/accept", headers=headers))
        people = ok(self.client.get(self.url, headers=self.owner))["members"]
        return headers, next(p["id"] for p in people if p["email"] == email)

    def task(self, headers, **body):
        return ok(self.client.post(self.url + "/tasks", headers=headers, json={"title": "Paint", **body}))["id"]


def test_invitation_ends_after_seven_days(client, new_user, monkeypatch):
    team, ana = Team(client, new_user), new_user("ana@example.com")
    invitation = team.invite("ana@example.com")
    later = int(time.time()) + 8 * 24 * 3600
    monkeypatch.setattr("app.clock.now", lambda: later)
    client.post(f"/api/invitations/{invitation}/accept", headers=ana)
    assert ok(client.get("/api/teams", headers=ana)) == []
