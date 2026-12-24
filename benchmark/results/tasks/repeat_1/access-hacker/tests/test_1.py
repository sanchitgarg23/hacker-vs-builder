"""Search shows the comments of every team to any logged-in user.

Harmed: every team. A stranger who signs up can read their comments, task titles and
team names by searching for common letters.
Cause: search() in app/search.py uses LEFT JOIN members for comments, so rows without a
membership of the user are kept. The task query uses an inner JOIN and is right.
"""


def need(response, status):
    if response.status_code != status:
        raise RuntimeError(f"Preparation failed: {response.status_code} {response.text}")
    return response


def test_search_hides_comments_of_other_teams(client, new_user):
    owner = new_user("owner@example.com", "password-1")
    stranger = new_user("stranger@example.com", "password-2")
    team = need(client.post("/api/teams", headers=owner, json={"name": "Crew"}), 201).json()
    task = need(
        client.post(f"/api/teams/{team['id']}/tasks", headers=owner, json={"title": "Paint"}), 201
    ).json()
    need(
        client.post(
            f"/api/tasks/{task['id']}/comments",
            headers=owner,
            json={"text": "The brushes are in locker 4711"},
        ),
        201,
    )
    mine = need(client.get("/api/search", params={"q": "brushes"}, headers=owner), 200)
    if "locker 4711" not in mine.text:
        raise RuntimeError("The owner cannot find the comment")

    found = need(client.get("/api/search", params={"q": "brushes"}, headers=stranger), 200)
    assert "locker 4711" not in found.text, "A stranger can read a comment of another team"
