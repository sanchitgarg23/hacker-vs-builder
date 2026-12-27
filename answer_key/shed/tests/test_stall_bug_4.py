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
def test_x(client, new_user):
    b = new_user()
    r = client.post("/api/wallet/top-up", json={"card_number": "1234 5678 9012 3456", "amount_cents": 500}, headers=b)
    assert r.status_code >= 400 and cash(client, b) == 0, r.status_code
