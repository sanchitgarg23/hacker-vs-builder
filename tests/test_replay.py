"""Watch the hack (replay.py): is the replay the real attack, and does it say so when it cannot be? Real container, no AI."""
import json
import shutil
from pathlib import Path

import pytest

import replay
from test_studio import page, saved  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
REFUND = '''"""A buyer can get money back twice.

The shop loses money.
"""
def test_x(client, new_user):
    buyer = new_user()
    client.post("/api/refund", json={"amount_cents": 500}, headers=buyer)
    again = client.post("/api/refund", json={"amount_cents": 500}, headers=buyer)
    assert again.status_code == 409, "the second refund was paid"
'''
SHOP = '''
import secrets
from fastapi import FastAPI, HTTPException
def create_app(db_path):
    app, paid = FastAPI(), []
    @app.post("/api/signup", status_code=201)
    def signup(body: dict): return {"token": secrets.token_hex(8)}
    @app.post("/api/refund")
    def refund(body: dict):
        if CHECK and paid: raise HTTPException(409, "Already refunded")
        paid.append(1)
        return {"ticket": secrets.token_hex(8), "paid_cents": 500}
    return app
'''


@pytest.fixture
def shop(tmp_path):
    """A site with one repaired bug."""
    site = tmp_path / "site"
    for folder, fixed in (("old", False), ("new", True)):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "main.py").write_text(SHOP.replace("CHECK", str(fixed)))
    shutil.copytree(tmp_path / "new", site / "app")
    (site / "bugs").mkdir()
    (site / "bugs/test_a.py").write_text(REFUND)
    replay.keep_versions(site, "r1_1", tmp_path / "old", tmp_path / "new")
    return site, {"id": "a", "file": "test_a.py", "title": "A buyer can get money back twice.", "status": "fixed", "versions": "r1_1"}


def test_the_real_attack_is_shown_and_then_refused(shop):
    story = replay.replay(*shop)
    signup, first, second = story["steps"]
    assert [s["attack"] for s in story["steps"]] == [False, False, True]
    assert (signup["who"], signup["does"], first["with"]) == ("Person 1", "signs up", [["amount", "$5.00"]])
    assert second["who"] == "Person 1" and second["old"]["words"] == "The site accepts it."
    assert second["new"] == {"status": 409, "words": "The site refuses: Already refunded"}
    assert (story["worked"], story["explained"], story["today"]) == ("the second refund was paid", "The shop loses money.", "pass")
    assert "Correct-horse-9" not in json.dumps(story)  # no passwords
    assert first["changed"] == []  # the ticket is new in every run, so it is no difference


def test_a_bug_that_came_back_is_not_called_safe(shop, tmp_path):
    site, finding = shop
    shutil.copy(tmp_path / "old/main.py", site / "app/main.py")
    assert replay.replay(site, finding)["today"] == "fail"


def test_what_cannot_be_replayed_says_why(shop, tmp_path):
    site, finding = shop
    for change, reason in (({"versions": None}, "before the program started"), ({"status": "open"}, "Only a repaired bug"),
                           ({"file": "test_r1_browser_tester_1.py"}, "in a browser"), ({"versions": "../.."}, "before the program")):  # fmt: skip
        with pytest.raises(replay.NoReplay, match=reason):
            replay.replay(site, {**finding, **change})
    replay.keep_versions(site, "r1_1", tmp_path / "new", tmp_path / "new")  # no proof, so no story
    with pytest.raises(replay.NoReplay, match="did not repeat the proof"):
        replay.replay(site, finding)


def test_an_attack_that_only_shows_later_begins_with_what_was_sent():
    def step(method, path, got, status=200):
        return {"kind": "request", "method": method, "path": path, "login": "", "sent": "", "status": status, "got": got}

    def run(entries):
        return [step("GET", "/api/log", []), step("POST", "/api/orders/1/refund", {"ok": True}), step("GET", "/api/log", entries)]

    steps = replay.compare(run([]), run([{"admin": "x"}]), run([]))
    assert [s["attack"] for s in steps] == [False, True, True]
    assert steps[2]["changed"] == [["number of entries", "0", "1"], ["entry 1, admin", "nothing", "x"]]


def test_secrets_are_not_shown():
    assert replay.shown("new_password", "abc") == replay.shown("cvc", "123") == "•••"
    assert replay.shown("number", "4242 4242 4242 4242") == "card ending 4242"
    assert replay.shown("price_cents", -250) == "-$2.50"


def test_the_page_replays_only_what_it_can(page, shop):  # noqa: F811
    site, finding = shop
    common = {"agent": "hunter", "round": 1, "reason": ""}
    folder = saved(page.sites, findings=[{**finding, **common}, {**finding, **common, "id": "b", "versions": None}])
    shutil.copytree(site, folder, dirs_exist_ok=True)
    assert [f["replay"] for f in page.get("/api/run/one").json()["findings"]] == [True, False]
    assert len(page.post("/api/replay", json={"site": "one", "bug": "a"}).json()["steps"]) == 3
    assert page.post("/api/replay", json={"site": "one", "bug": "b"}).status_code == 409
    assert page.post("/api/replay", json={"site": "one", "bug": "c"}).status_code == 404
