"""A person who left a team can still read and change the tasks they created there.

Harmed: the team. PATCH /api/tasks/{id} returns the whole current task to somebody outside
the team, including text written after they left, and also saves their change.
Cause: app/permissions.py, require_task_editor(). It returns early for the creator of the
task and never checks that this person is still in the team.
"""


def test_former_member_gets_no_task_data(client, new_user):
    def need(response, status):
        if response.status_code != status:
            raise RuntimeError(f"preparation failed: {response.request.url} gave {response.status_code}")
        return response

    owner = new_user("owner@example.com", "long password 1")
    member = new_user("member@example.com", "long password 2")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()["id"]
    url = f"/api/teams/{team}"
    body = {"email": "member@example.com", "role": "member"}
    invitation = need(client.post(url + "/invitations", headers=owner, json=body), 201).json()["id"]
    need(client.post(f"/api/invitations/{invitation}/accept", headers=member), 200)
    created = need(client.post(url + "/tasks", headers=member, json={"title": "Plan"}), 201)
    task_url = f"/api/tasks/{created.json()['id']}"

    people = need(client.get(url, headers=owner), 200).json()["members"]
    member_id = next((p["id"] for p in people if p["email"] == "member@example.com"), None)
    if member_id is None:
        raise RuntimeError("the member is not in the team")
    need(client.delete(f"{url}/members/{member_id}", headers=owner), 204)
    secret = "The zebra code is 4711"
    need(client.patch(task_url, headers=owner, json={"description": secret}), 200)

    answer = client.patch(task_url, headers=member, json={"title": "Changed by an outsider"})
    assert answer.status_code in (403, 404) and secret not in answer.text, (
        f"a removed member got {answer.status_code} with: {answer.text}"
    )
