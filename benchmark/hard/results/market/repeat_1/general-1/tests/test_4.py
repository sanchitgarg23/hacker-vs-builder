"""After a shop is handed over, its money still belongs to the old owner.

Harmed: the new owner, who cannot see or pay out the money of the shop, while the old owner can take it.
Cause: hand_over() in app/shops/team.py changes the roles in shop_members but not shops.owner_id, which
require_owner() in app/people/permissions.py uses for payouts, statements, closing and handing over.
"""


def test_the_new_owner_controls_the_money(client, new_user):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    old, mia = new_user(), new_user("mia@example.com", "Correct-horse-9")
    shop = f"/shops/{call('POST', '/shops', old, name='Lamps')['id']}"
    invitation = call("POST", shop + "/invitations", old, email="mia@example.com", role="manager")
    call("POST", f"/invitations/{invitation['id']}/accept", mia)
    call("POST", shop + "/hand-over", old, user_id=call("GET", "/me", mia)["id"])

    for_new = client.get(f"/api{shop}/payouts", headers=mia).status_code
    for_old = client.get(f"/api{shop}/payouts", headers=old).status_code
    assert for_new == 200, f"The new owner gets {for_new} for the money of the shop"
    assert for_old in (403, 404), f"The old owner still gets {for_old} for the money of the shop"
