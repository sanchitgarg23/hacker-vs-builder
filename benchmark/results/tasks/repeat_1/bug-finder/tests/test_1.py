"""Search shows comments from teams the user does not belong to.

Harmed: every team, because its comments and task titles appear in the search results of
people outside it, and every user, whose results are mixed with those of strangers.
Cause: search() in app/search.py uses LEFT JOIN members in the comment query, so rows
without a membership are kept. The task query correctly uses JOIN.
"""


def test_search_leaves_out_comments_of_other_teams(client, new_user):
    owner, stranger = new_user("owner@example.com"), new_user("stranger@example.com")
    team = client.post("/api/teams", headers=owner, json={"name": "Crew"})
    if team.status_code != 201:
        raise RuntimeError("could not create the team")
    task = client.post(
        f"/api/teams/{team.json()['id']}/tasks", headers=owner, json={"title": "Paint"}
    )
    if task.status_code != 201:
        raise RuntimeError("could not create the task")
    comment = client.post(
        f"/api/tasks/{task.json()['id']}/comments", headers=owner, json={"text": "Buy brushes"}
    )
    if comment.status_code != 201:
        raise RuntimeError("could not create the comment")
    mine = client.get("/api/search", params={"q": "brushes"}, headers=owner)
    if mine.status_code != 200 or len(mine.json()["comments"]) != 1:
        raise RuntimeError("the owner cannot find the comment")

    found = client.get("/api/search", params={"q": "brushes"}, headers=stranger)
    if found.status_code != 200:
        raise RuntimeError("the search of the other user did not work")
    assert found.json()["comments"] == []
