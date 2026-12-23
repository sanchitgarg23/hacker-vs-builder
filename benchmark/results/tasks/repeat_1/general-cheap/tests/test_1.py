"""Search shows comments from teams the user does not belong to.

Every team is harmed: any account can read its comments, task titles and team name.
Cause: app/search.py uses LEFT JOIN members for comments, so non-members are not filtered out.
"""


def test_search_hides_other_teams_comments(client, new_user):
    owner = new_user("owner@example.com", "password123")
    outsider = new_user("outsider@example.com", "password123")
    team = client.post("/api/teams", json={"name": "Secret"}, headers=owner)
    if team.status_code != 201:
        raise RuntimeError(team.text)
    task = client.post(f"/api/teams/{team.json()['id']}/tasks", json={"title": "Plan"}, headers=owner)
    if task.status_code != 201:
        raise RuntimeError(task.text)
    comment = client.post(
        f"/api/tasks/{task.json()['id']}/comments", json={"text": "zebra budget"}, headers=owner
    )
    if comment.status_code != 201:
        raise RuntimeError(comment.text)

    found = client.get("/api/search?q=zebra", headers=outsider)
    if found.status_code != 200:
        raise RuntimeError(found.text)
    assert found.json()["comments"] == []
