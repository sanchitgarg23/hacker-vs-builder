"""The design check: are the points counted strictly, and does the send-back loop keep its limits? Stand-in agents, real pictures."""
import json
from pathlib import Path

import pytest

import design
from test_b_loop import DEMO_PAGE, FIXED_MAIN, SMALL_TEST, loop  # noqa: F401
from test_studio import page, saved  # noqa: F401


def review(points=2, fix=("Make the buttons larger",), **other):
    checks = [{"check": name, "points": other.get(name, points), "why": f"seen {name}"} for name in design.CHECKS]
    return {"checks": checks, "fix": list(fix)}


def read(tmp_path, answer):
    (tmp_path / "design.json").write_text(answer if isinstance(answer, str) else json.dumps(answer))
    return design.read_review(tmp_path / "design.json")


def test_points_are_counted_by_code_and_not_by_the_judge(tmp_path):
    assert read(tmp_path, {**review(), "score": 5, "passed": False})["passed"] is True
    assert (read(tmp_path, review(1))["score"], read(tmp_path, review(1))["passed"]) == (50, False)
    assert read(tmp_path, review(first_look=1, type=1, colour=1, tasks=1))["passed"] is True  # 80
    assert read(tmp_path, review(first_look=1, type=1, colour=1, tasks=1, phone=1))["passed"] is False  # 75
    one_zero = read(tmp_path, review(phone=0))
    assert (one_zero["score"], one_zero["passed"]) == (90, False)  # good, but useless on a phone


def test_answers_that_are_incomplete_or_invented_do_not_count(tmp_path):
    some = review()
    for bad in ("not json", "[]", {"checks": some["checks"][1:]}, review(3), review(True), review("2"), review(-1), {"checks": "x"}):
        assert read(tmp_path, bad) is None, bad
    assert design.read_review(tmp_path / "missing.json") is None


def new_page(text):
    return DEMO_PAGE.replace("</title>", f" {text}</title>")


def prepare(loop, *reviews):  # noqa: F811
    loop.prepare("builder-v6", {"app/main.py": FIXED_MAIN, "app/static/index.html": new_page(1), "tests/test_shop.py": SMALL_TEST}, call=1)
    for call in (2, 3, 4):
        loop.prepare("builder-v6", {"app/static/index.html": new_page(call)}, call=call)
    for call, answer in enumerate(reviews, 1):
        loop.prepare("design-judge", {"design.json": answer}, call=call)


def calls(loop, agent):  # noqa: F811
    return len(list((loop.folder / agent).glob("prompt_*.txt")))


def build(loop, *more, **options):  # noqa: F811
    return loop.run("A small shop", "--rounds", "1", *more, team=False, **options)


def html(loop):  # noqa: F811
    return (loop.site / "app/static/index.html").read_text()


def test_a_weak_design_goes_back_until_it_passes(loop):  # noqa: F811
    prepare(loop, review(1), review(2))
    state = build(loop)
    assert [(look["score"], look["passed"]) for look in state["design"]] == [(50, False), (100, True)]
    assert (calls(loop, "builder-v6"), html(loop), state["design_left"]) == (2, new_page(2), None)
    asked = (loop.folder / "builder-v6/prompt_2.txt").read_text()
    assert "Make the buttons larger" in asked and "seen phone" in asked
    assert "pictures/desktop_1.jpg" in (loop.folder / "builder-v6/files_2.txt").read_text()
    # The judge sees pictures, never the code, and hears what it asked for last time.
    files = (loop.folder / "design-judge/files_2.txt").read_text().split("\n")
    assert files == [".claude/agents/design-judge.md", "pictures/desktop_1.jpg", "pictures/phone_1.jpg"]
    assert "Make the buttons larger" in (loop.folder / "design-judge/prompt_2.txt").read_text()
    assert (loop.site / "design/look_2/phone_1.jpg").read_bytes()[:2] == b"\xff\xd8"


def test_the_limit_holds_and_the_run_goes_on(loop):  # noqa: F811
    prepare(loop, review(1), review(1), review(1), review(2))
    state = build(loop)
    assert (calls(loop, "builder-v6"), calls(loop, "design-judge"), calls(loop, "hunter")) == (1 + design.RETURNS, 1 + design.RETURNS, 1)
    assert state["status"] == "finished" and "does not pass" in loop.output


def test_a_worse_design_is_thrown_away(loop):  # noqa: F811
    prepare(loop, review(1, phone=2, type=2), review(1))  # 60 and then 50
    state = build(loop)
    assert html(loop) == new_page(1) and calls(loop, "builder-v6") == 2
    assert [look.get("thrown_away") for look in state["design"]] == [None, True]


def test_a_difference_as_small_as_the_judges_own_wobble_is_not_worse(loop):  # noqa: F811
    prepare(loop, review(1, phone=2), review(1), review(2))  # 55, 50, 100
    state = build(loop)
    assert html(loop) == new_page(3) and [look["score"] for look in state["design"]] == [55, 50, 100]


def test_a_redesign_that_breaks_the_site_never_reaches_it(loop):  # noqa: F811
    prepare(loop, review(1))
    for call in (2, 3):
        loop.prepare("builder-v6", {"app/main.py": "raise SystemExit"}, call=call)
    state = build(loop)
    assert (html(loop), loop.main(), state["status"]) == (new_page(1), FIXED_MAIN, "finished")
    assert calls(loop, "builder-v6") == 3 and calls(loop, "hunter") == 1


def test_without_a_usable_answer_there_is_no_score(loop):  # noqa: F811
    prepare(loop, "I like it", "I like it")
    state = build(loop)
    assert (state["design"], state["status"], calls(loop, "design-judge")) == ([], "finished", 2)


def test_the_design_check_goes_on_after_a_usage_limit(loop):  # noqa: F811
    prepare(loop, review(2), review(2))
    loop.error("design-judge", "You've hit your session limit · resets 8pm")
    assert build(loop, code=1)["design_left"] == design.RETURNS
    (loop.folder / "design-judge/error.txt").unlink()
    state = loop.run("--continue", str(loop.site), "--rounds", "1", team=False)
    assert [look["score"] for look in state["design"]] == [100] and calls(loop, "builder-v6") == 1


def test_the_page_shows_only_the_judges_pictures(page):  # noqa: F811
    folder = saved(page.sites, design=[{"look": 1, "score": 50, "passed": False, "checks": [], "fix": [], "views": []}])
    (folder / "design/look_1").mkdir(parents=True)
    (folder / "design/look_1/phone_2.jpg").write_bytes(b"\xff\xd8picture")
    assert page.get("/api/run/one").json()["design"][0]["score"] == 50
    answer = page.get("/api/picture/one/1/phone/2")
    assert (answer.content, answer.headers["content-type"]) == (b"\xff\xd8picture", "image/jpeg")
    for bad, code in (("one/1/phone/3", 404), ("two/1/phone/2", 404), ("one/1/..%2Fphone/2", 404), ("one/1/other/2", 422), ("one/x/phone/2", 422)):
        assert page.get(f"/api/picture/{bad}").status_code == code, bad


@pytest.mark.parametrize("wide, words", [(0, ""), (40, "40 pixels wider")])
def test_the_judge_hears_what_was_measured(wide, words):
    text = design.prompt("A shop", "", [{"picture": "phone_1.jpg", "address": "start page", "too_wide": wide}], "", [])
    assert (words in text) and ("scrolls sideways" in text) == bool(wide)
    assert all(name in text for name in design.CHECKS)
