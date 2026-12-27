CARD = "4242 4242 4242 4242"
def start(client, new_user, price=1000, stock=1):
    s = new_user()
    item = client.post("/api/items", json={"title": "Lamp", "price_cents": price, "stock": stock}, headers=s).json()["id"]
    return s, item
def buyer(client, new_user, money=5000):
    b = new_user()
    client.post("/api/wallet/top-up", json={"card_number": CARD, "amount_cents": money}, headers=b)
    return b
def cash(client, who):
    return client.get("/api/wallet", headers=who).json()["wallet_cents"]
def test_x(client, new_user, at_the_same_moment):
    s, item = start(client, new_user); a, b = buyer(client, new_user), buyer(client, new_user)
    at_the_same_moment(*[lambda h=h: client.post(f"/api/items/{item}/buy", headers=h) for h in (a, b)])
    n = sum(len(client.get("/api/orders", headers=h).json()) for h in (a, b))
    assert n == 1, n
