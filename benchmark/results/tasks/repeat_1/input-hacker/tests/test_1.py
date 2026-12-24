"""Search shows comments from every team to any logged-in user.

Harmed: every team. A stranger who only signs up can read its comments, task titles and
team name.
Cause: app/search.py, search(). The query for comments uses LEFT JOIN members, so rows of
teams without a membership of the user are kept. The query for tasks uses JOIN.
"""


def test_search_hides_comments_of_other_teams(client, new_user):
    def post(url, headers, body):
        response = client.post(url, headers=headers, json=body)
        if response.status_code != 201:
            raise RuntimeError(f"preparation failed: {url} gave {response.status_code}")
        return response.json()["id"]

    owner, stranger = new_user(), new_user()
    team_id = post("/api/teams", owner, {"name": "Hidden crew"})
    task_id = post(f"/api/teams/{team_id}/tasks", owner, {"title": "Hidden plan"})
    post(f"/api/tasks/{task_id}/comments", owner, {"text": "The zebra code is 4711"})

    found = client.get("/api/search", params={"q": "zebra"}, headers=stranger)
    if found.status_code != 200:
        raise RuntimeError(f"search gave {found.status_code}")
    assert found.json()["comments"] == [], "a stranger can read the comments of another team"
