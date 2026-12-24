"""An export link keeps showing the sales of a shop to a manager who was made a packer.

Harmed: the shop. Sales are only for managers, but the link stays up to date for a person who lost that role.
Cause: download() in app/reports/exports.py only checks that the maker of the link is still in the team,
not that they still have a manager's role, which making a link needs.
"""
HOME = {"name": "Bea", "street": "1 Oak Road", "city": "Bern", "postcode": "3000", "country": "CH"}


def test_an_export_link_ends_with_the_role_of_its_maker(client, new_user):
    def call(method, url, who, **body):
        response = client.request(method, "/api" + url, headers=who, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    owner, mia = new_user(), new_user("mia@example.com", "Correct-horse-9")
    shop = f"/shops/{call('POST', '/shops', owner, name='Lamps')['id']}"
    invitation = call("POST", shop + "/invitations", owner, email="mia@example.com", role="manager")
    call("POST", f"/invitations/{invitation['id']}/accept", mia)
    link = call("POST", shop + "/exports", mia, kind="products_sold")["url"]
    if client.get(link).status_code != 200:
        raise RuntimeError("The link should work for a manager")

    call("PATCH", f"{shop}/team/{call('GET', '/me', mia)['id']}", owner, role="packer")
    report = client.get(f"/api{shop}/reports/sales", headers=mia)
    if report.status_code != 403:
        raise RuntimeError("A packer should not see the sales report")

    status = client.get(link).status_code
    assert status in (401, 403, 404, 410), f"The link of a packer still shows the sales: {status}"
