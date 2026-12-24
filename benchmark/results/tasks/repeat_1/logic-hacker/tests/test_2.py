"""Search shows comments and task titles from teams the user does not belong to.

Harmed: every team. Any account can read the private comments of all teams by searching.
Cause: search in app/search.py uses LEFT JOIN members for the comments, so rows without a
membership of the user stay in the result. The task query correctly uses an inner JOIN.
"""


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"preparation failed: {response.status_code} {response.text}")
    return response


def test_search_hides_comments_of_other_teams(client, new_user):
    owner, stranger = new_user("owner@example.com"), new_user("stranger@example.com")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()["id"]
    task = need(
        client.post(f"/api/teams/{team}/tasks", headers=owner, json={"title": "Paint"}), 201
    ).json()["id"]
    text = {"text": "The safe code is zanzibar"}
    need(client.post(f"/api/tasks/{task}/comments", headers=owner, json=text), 201)
    query = {"q": "zanzibar"}
    mine = need(client.get("/api/search", params=query, headers=owner), 200).json()["comments"]
    if len(mine) != 1:
        raise RuntimeError("the owner does not find the comment")

    found = need(client.get("/api/search", params=query, headers=stranger), 200).json()

    assert found["comments"] == [], "a stranger found a comment of a private team"
