"""A manager who was made a packer can still download sales and order lists with old export links.

Harmed: the shop, whose figures stay open to a person who may no longer see them.
Cause: app/reports/exports.py download() accepts any team role, although only managers may make or
read these reports.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_link_dies_with_the_manager_role(client, new_user):
    owner = new_user("owner@example.com", "password123")
    helper = new_user("helper@example.com", "password123")
    shop = ok(client.post("/api/shops", json={"name": "Shop"}, headers=owner), 201)["id"]
    base = f"/api/shops/{shop}"
    invitation = ok(client.post(f"{base}/invitations",
                                json={"email": "helper@example.com", "role": "manager"},
                                headers=owner), 201)["id"]
    ok(client.post(f"/api/invitations/{invitation}/accept", headers=helper), 200)
    url = ok(client.post(f"{base}/exports", json={"kind": "products_sold"}, headers=helper),
             201)["url"]
    helper_id = ok(client.get("/api/me", headers=helper), 200)["id"]
    ok(client.patch(f"{base}/team/{helper_id}", json={"role": "packer"}, headers=owner), 200)

    status = client.get(url).status_code

    assert status in (401, 403, 404, 410), "a packer can still download the sales list"
