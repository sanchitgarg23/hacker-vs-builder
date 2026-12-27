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


def test_a_rental_from_booking_to_review(client, new_user):
    owner, renter, tool, booking = rental(client, new_user)
    assert money(client, renter) == 13_000
    assert client.post(booking + "/accept", headers=owner).status_code == 200
    assert client.post(booking + "/returned", json={"damage_cents": 700}, headers=owner).status_code == 200
    assert (money(client, renter), money(client, owner)) == (17_300, 2700)
    assert client.post(booking + "/review", json={"stars": 4}, headers=renter).status_code == 201
    assert client.get("/api/tools").json()[0]["stars"] == 4
    assert client.post("/api/wallet/payout", json={"amount_cents": 2700}, headers=owner).status_code == 201
    assert money(client, owner) == 0


def test_a_cancelled_and_a_declined_booking_cost_nothing(client, new_user):
    owner, renter, tool, booking = rental(client, new_user)
    assert client.post(booking + "/cancel", headers=renter).status_code == 200
    again = client.post(f"/api/tools/{tool}/bookings", json={"first_day": day(3), "last_day": day(4)}, headers=renter).json()["id"]
    assert client.post(f"/api/bookings/{again}/decline", headers=owner).status_code == 200
    assert money(client, renter) == 20_000


def test_helpers_and_messages(client, new_user):
    owner, renter, tool, booking = rental(client, new_user)
    helper = new_user("helper@example.com", "a-long-password")
    assert client.post(booking + "/accept", headers=helper).status_code == 404
    assert client.post("/api/helpers", json={"email": "helper@example.com"}, headers=owner).status_code == 204
    assert client.post(booking + "/accept", headers=helper).status_code == 200
    assert client.post(booking + "/messages", json={"text": "Hello"}, headers=renter).status_code == 201
    assert client.get(booking, headers=owner).json()["messages"] == [{"mine": False, "text": "Hello"}]


def test_the_voucher_and_wrong_wishes(client, new_user):
    owner, renter, tool, booking = rental(client, new_user, use_voucher=True)
    assert money(client, renter) == 13_500
    for first, last in ((3, 4), (-1, 1), (9, 8)):
        assert client.post(f"/api/tools/{tool}/bookings", json={"first_day": day(first), "last_day": day(last)}, headers=renter).status_code in (409, 422)
    assert client.post("/api/wallet/top-up", json={"card_number": "1234 5678 9012 3456", "amount_cents": 1}, headers=renter).status_code == 422
