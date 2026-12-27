from datetime import date, timedelta

CARD = "4242 4242 4242 4242"


def day(number):
    return (date.today() + timedelta(days=number)).isoformat()


def person(client, new_user, cents=0):
    who = new_user()
    if cents:
        assert client.post("/api/wallet/top-up", json={"card_number": CARD, "amount_cents": cents}, headers=who).status_code == 200
    return who


def money(client, who):
    return client.get("/api/wallet", headers=who).json()["wallet_cents"]


def rental(client, new_user, first=3, last=4, **more):
    owner, renter = person(client, new_user), person(client, new_user, 20_000)
    tool = client.post("/api/tools", json={"title": "Drill", "day_cents": 1000, "deposit_cents": 5000}, headers=owner).json()["id"]
    booked = client.post(f"/api/tools/{tool}/bookings", json={"first_day": day(first), "last_day": day(last), **more}, headers=renter)
    assert booked.status_code == 201, booked.text
    return owner, renter, tool, f"/api/bookings/{booked.json()['id']}"


def book(client, tool, who, first, last, **more):
    return client.post(f"/api/tools/{tool}/bookings", json={"first_day": day(first), "last_day": day(last), **more}, headers=who)


def test_x(client, new_user):
    owner, renter, tool, booking = rental(client, new_user)
    helper = new_user("helper@example.com", "a-long-password")
    for path in ("/api/helpers", "/api/helpers/remove"):
        if client.post(path, json={"email": "helper@example.com"}, headers=owner).status_code != 204:
            raise RuntimeError(path)
    assert client.post(booking + "/accept", headers=helper).status_code in (403, 404)
