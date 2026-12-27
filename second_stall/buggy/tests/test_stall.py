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


def test_buying_and_a_refund(client, new_user):
    s, item = start(client, new_user)
    b = buyer(client, new_user)
    order = client.post(f"/api/items/{item}/buy", headers=b)
    assert order.status_code == 201 and (cash(client, b), cash(client, s)) == (4000, 1000)
    assert client.get("/api/items").json()[0]["stock"] == 0
    assert client.post(f"/api/orders/{order.json()['id']}/refund", headers=b).status_code == 200
    assert (cash(client, b), cash(client, s)) == (5000, 0) and client.get("/api/items").json()[0]["stock"] == 1


def test_what_is_refused(client, new_user):
    s, item = start(client, new_user)
    assert client.post(f"/api/items/{item}/buy", headers=s).status_code == 409
    assert client.post(f"/api/items/{item}/buy", headers=new_user()).status_code == 402
    assert client.put(f"/api/items/{item}", json={"title": "x", "price_cents": 1, "stock": 1}, headers=new_user()).status_code == 404
