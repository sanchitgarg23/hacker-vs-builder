"""Changing a saved stock view puts the sort text straight into SQL (SQL injection).

Harmed: everybody, because any team member of any shop (anybody can open one) can read the whole
database, for example password hashes, through the order of the rows.
Cause: app/reports/saved_views.py change_view() stores `sort` without check_sort(), and
app/reports/stock_list.py rows() puts it into ORDER BY.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_changed_sort_cannot_run_sql(client, new_user):
    owner = new_user("owner@example.com", "password123")
    shop = ok(client.post("/api/shops", json={"name": "Shop"}, headers=owner), 201)["id"]
    base = f"/api/shops/{shop}"
    product = ok(client.post(f"{base}/products", json={"title": "Cup"}, headers=owner), 201)["id"]
    for sku, price in (("A", 100), ("B", 200)):
        ok(client.post(f"{base}/products/{product}/variants",
                       json={"sku": sku, "price_cents": price}, headers=owner), 201)
    view = ok(client.post(f"{base}/stock-views", json={"name": "v"}, headers=owner), 201)["id"]

    orders = []
    for email in ("owner@example.com", "nobody@example.com"):
        sort = (f"CASE WHEN (SELECT COUNT(*) FROM users WHERE email='{email}')>0 "
                "THEN price_cents ELSE -price_cents END")
        client.patch(f"{base}/stock-views/{view}", json={"sort": sort}, headers=owner)
        rows = ok(client.get(f"{base}/stock-views/{view}/rows", headers=owner), 200)
        orders.append([row["sku"] for row in rows])

    assert orders[0] == orders[1], "the order of the rows answers questions about other tables"
