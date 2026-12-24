"""Handing a shop over does not move the money rights to the new owner.

Harmed: the new owner, who cannot see or get the shop's money, while the old owner (now only a
manager) can still pay it out to himself and close the shop.
Cause: app/shops/team.py hand_over() changes shop_members only, not shops.owner_id, which
require_owner() in app/people/permissions.py checks.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_money_belongs_to_the_new_owner(client, new_user):
    old = new_user("old@example.com", "password123")
    new = new_user("new@example.com", "password123")
    shop = ok(client.post("/api/shops", json={"name": "Shop"}, headers=old), 201)["id"]
    base = f"/api/shops/{shop}"
    invitation = ok(client.post(f"{base}/invitations",
                                json={"email": "new@example.com", "role": "manager"},
                                headers=old), 201)["id"]
    ok(client.post(f"/api/invitations/{invitation}/accept", headers=new), 200)
    new_id = ok(client.get("/api/me", headers=new), 200)["id"]
    ok(client.post(f"{base}/hand-over", json={"user_id": new_id}, headers=old), 200)

    for_old = client.get(f"{base}/payouts", headers=old).status_code
    for_new = client.get(f"{base}/payouts", headers=new).status_code

    assert for_old in (403, 404), "the old owner still has the shop's money"
    assert for_new == 200, "the new owner cannot see the shop's money"
