"""Changing a saved stock view puts the user's text into an SQL command (SQL injection).

Harmed: everybody. Anybody can open a shop and then read any table by asking yes/no questions, for
example email addresses, password hashes or the money of other shops.
Cause: change_view() in app/reports/saved_views.py stores `sort` without check_sort(), which
save_view() does use. stock_list.rows() then writes it into ORDER BY.
"""


def test_the_sort_order_of_a_changed_view_is_not_run_as_sql(client, new_user):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    new_user("victim@example.com", "Correct-horse-9")
    owner = new_user()
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    product = f"{shop}/products/{call('POST', shop + '/products', owner, title='Lamp')['id']}"
    call("POST", product + "/variants", owner, name="Small", sku="S", price_cents=100)
    call("POST", product + "/variants", owner, name="Large", sku="L", price_cents=900)
    view = f"{shop}/stock-views/{call('POST', shop + '/stock-views', owner, name='V', sort='sku')['id']}"

    def order_for(email):
        """The order of the list, if its sort order asks whether somebody has an account."""
        sort = (f"(CASE WHEN EXISTS (SELECT 1 FROM users WHERE email = '{email}') "
                "THEN price_cents ELSE -price_cents END)")
        changed = client.patch("/api" + view, headers=owner, json={"sort": sort})
        if changed.status_code >= 300:
            return "refused"
        rows = client.get(f"/api{view}/rows", headers=owner)
        return [row["sku"] for row in rows.json()] if rows.status_code == 200 else "refused"

    known, unknown = order_for("victim@example.com"), order_for("nobody@example.com")
    assert known == unknown, f"The list tells who has an account: {known} and {unknown}"
