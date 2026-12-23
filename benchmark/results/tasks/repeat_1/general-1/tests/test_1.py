"""Search shows the comments of every team to any logged-in user.

Harmed: every team, because outsiders can read their private comments, task titles and team name.
Cause: app/search.py, search(): the comment query uses LEFT JOIN members, which keeps the
comments of teams where the user is not a member. The task query correctly uses JOIN.
"""


def ok(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response.json()


def test_search_hides_comments_of_other_teams(client, new_user):
    owner = new_user("owner@example.com", "password-1")
    stranger = new_user("stranger@example.com", "password-2")
    team = ok(client.post("/api/teams", headers=owner, json={"name": "Private crew"}), 201)
    task = ok(
        client.post(f"/api/teams/{team['id']}/tasks", headers=owner, json={"title": "Budget"}), 201
    )
    ok(
        client.post(
            f"/api/tasks/{task['id']}/comments", headers=owner, json={"text": "zebracode is 4711"}
        ),
        201,
    )
    mine = ok(client.get("/api/search", params={"q": "zebracode"}, headers=owner), 200)
    if len(mine["comments"]) != 1:
        raise RuntimeError("the owner cannot find the comment")

    found = client.get("/api/search", params={"q": "zebracode"}, headers=stranger)
    if found.status_code != 200:
        raise RuntimeError(f"search failed: {found.status_code}")
    assert found.json()["comments"] == [], "a stranger can read comments of another team"
