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


class Gym:
    def __init__(self, client, new_user, db_path):
        self.client, self.new_user, self.db_path, self.rooms = client, new_user, db_path, 0

    def trainer(self, email):
        headers = self.new_user(email)
        set_role(self.db_path, email, "trainer")
        return headers

    def member(self, plan="plus"):
        headers = self.new_user()
        ok(self.client.post("/api/memberships", headers=headers, json={"plan": plan}))
        return headers

    def add_class(self, trainer, hours=48, capacity=5):
        body = {"title": "Yoga", "room": "studio", "starts_at": at(hours), "minutes": 60, "capacity": capacity}
        return ok(self.client.post("/api/classes", headers=trainer, json=body))["id"]

    def book(self, headers, class_id):
        return self.client.post("/api/bookings", headers=headers, json={"class_id": class_id})


def test_cancelled_places_are_free_again(client, new_user, db_path):
    gym = Gym(client, new_user, db_path)
    class_id, member = gym.add_class(gym.trainer("own@example.com")), gym.member()
    booking = ok(gym.book(member, class_id))
    ok(client.delete(f"/api/bookings/{booking['id']}", headers=member))
    assert ok(client.get(f"/api/classes/{class_id}"))["free_places"] == 5
