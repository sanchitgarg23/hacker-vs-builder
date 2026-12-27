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
    s, item = start(client, new_user); b = buyer(client, new_user)
    o = client.post(f"/api/items/{item}/buy", headers=b).json()["id"]
    client.put(f"/api/items/{item}", json={"title": "Lamp", "price_cents": 1, "stock": 0}, headers=s)
    client.post(f"/api/orders/{o}/refund", headers=b)
    assert cash(client, b) == 5000, cash(client, b)
