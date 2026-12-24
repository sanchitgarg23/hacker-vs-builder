"""The page, products and orders."""


def order(client, headers, *items, address="1 Main Street"):
    lines = [{"product_id": product, "quantity": quantity} for product, quantity in items]
    return client.post("/api/orders", headers=headers, json={"address": address, "items": lines})


def stock(client, product):
    return {p["id"]: p["stock"] for p in client.get("/api/products").json()}[product]


def test_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Corner Store" in response.text


def test_products_are_public(client):
    products = client.get("/api/products").json()
    assert len(products) == 4
    assert products[0] == {"id": 1, "name": "Enamel mug", "price_cents": 1200, "stock": 50}


def test_order_total_and_stock(client, new_user):
    response = order(client, new_user(), (1, 2), (3, 1))
    assert response.status_code == 201
    assert response.json()["total_cents"] == 2 * 1200 + 650
    assert stock(client, 1) == 48
    assert stock(client, 3) == 99


def test_customer_sees_their_orders(client, new_user):
    headers = new_user()
    placed = order(client, headers, (2, 1), address="5 Oak Road").json()
    assert client.get("/api/orders", headers=headers).json() == [placed]
    detail = client.get(f"/api/orders/{placed['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json() == placed
    assert detail.json()["address"] == "5 Oak Road"


def test_orders_need_login(client):
    assert order(client, {}, (1, 1)).status_code == 401
    assert client.get("/api/orders").status_code == 401
    assert client.get("/api/orders/1").status_code == 401


def test_cannot_order_more_than_the_stock(client, new_user):
    assert order(client, new_user(), (4, 6)).status_code == 409
    assert stock(client, 4) == 5


def test_bad_orders_are_refused(client, new_user):
    headers = new_user()
    assert order(client, headers, (1, 0)).status_code == 422
    assert order(client, headers, (1, -1)).status_code == 422
    assert order(client, headers).status_code == 422
    assert order(client, headers, (999, 1)).status_code == 404


def test_missing_order_is_404(client, new_user):
    assert client.get("/api/orders/12345", headers=new_user()).status_code == 404
