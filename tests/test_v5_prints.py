"""v5: are the print shop's bugs fair, are the answers hidden, and is the comparison honest? No Claude usage."""
import json
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import check_prints
import compare_hunters
import referee
import run
from test_b_loop import agents_called, loop, verdict  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
KEY = ROOT / "answer_key/prints"
sys.path.insert(0, str(KEY))
from print_bugs import BUGGY, BUGS, CLEAN, write_version  # noqa: E402

ANSWERS = {n: KEY / f"tests/test_print_bug_{n}.py" for n in BUGS}
AGENTS = ROOT / ".claude/agents"
WRONG = '"""Prices are secret."""\ndef test_x(client):\n    assert client.get("/api/sizes").status_code == 401\n'
CORRECT = '"""Pictures need no login."""\ndef test_x(client):\n    assert client.get("/api/pictures").status_code == 401\n'


def files_of(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}  # fmt: skip


# The bugs


def test_three_bugs_of_each_kind():
    assert [bug["kind"] for bug in BUGS.values()] == ["upload"] * 3 + ["payment"] * 3


def test_buggy_shop_is_the_clean_one_with_the_six_bugs(tmp_path):
    write_version(tmp_path / "again", BUGS)
    assert files_of(tmp_path / "again") == files_of(BUGGY)


@pytest.mark.parametrize("shop", [CLEAN, BUGGY], ids=["clean", "buggy"])
def test_feature_tests_pass_and_give_nothing_away(shop):
    assert {r.result for r in referee.judge_many(shop, referee.feature_tests(shop))} == {"pass"}


def test_every_answer_test_reacts_only_to_its_own_bug(tmp_path):
    shops, there = {"clean": CLEAN, "buggy": BUGGY}, {"clean": set(), "buggy": set(BUGS)}
    for n in BUGS:
        for name, bugs in ((f"only {n}", {n}), (f"all but {n}", set(BUGS) - {n})):
            shops[name], there[name] = tmp_path / name, bugs
            write_version(shops[name], sorted(bugs))
    jobs = [(shop, n) for shop in shops for n in BUGS]
    with ThreadPoolExecutor(5) as pool:
        results = pool.map(lambda job: referee.judge(shops[job[0]], ANSWERS[job[1]]).result, jobs)
        assert dict(zip(jobs, results)) == {(shop, n): "fail" if n in there[shop] else "pass" for shop, n in jobs}


# The hunters


def test_new_hunter_is_the_old_one_with_two_more_parts():
    old, new = ((AGENTS / f"{name}.md").read_text() for name in ("hunter", "hunter-v5"))
    new = new.replace("name: hunter-v5", "name: hunter")
    new = new.replace("It has six parts. The last two matter only if the site takes files or payments.", "It has four parts.")
    start, end = new.index("Files that people upload"), new.index("How to work:")
    assert new[:start] + new[end:] == old
    assert "model: sonnet" in old


def test_both_hunters_have_the_same_limits():
    assert run.MINUTES["hunter"] == run.MINUTES["hunter-v5"]
    assert run.MAX_FINDINGS["hunter"] == run.MAX_FINDINGS["hunter-v5"]


@pytest.mark.parametrize("agent", ["hunter", "hunter-v5"])
def test_agents_get_nothing_from_the_answers(agent):
    titles = [bug["title"] for bug in BUGS.values()]
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name).resolve()
        run.prepare_folder(folder, BUGGY, agent)
        files = files_of(folder)
        assert set(files) == {f".claude/agents/{agent}.md", "CONTRACT.md"} | {f for f in files_of(BUGGY) if f != "IDEA.md"}
        for text in (content.decode() for content in files.values()):
            assert not any(title in text for title in titles)
            assert not re.search(r"planted|answer_key|buggy|hidden bug", text, re.I)


# The comparison


def result(found=0, false_alarms=0):
    return {"found": list(range(found)), "false_alarms": ["x"] * false_alarms}


@pytest.mark.parametrize("old, new, clean, better", [
    (result(4), result(5), result(), True),
    (result(5), result(5), result(), False),       # a tie keeps the old one
    (result(5), result(4), result(), False),
    (result(4), result(6, 1), result(), False),    # more bugs, but also more false alarms
    (result(4), result(6), result(0, 1), False),   # a false alarm on the clean copy counts too
    (result(4, 1), result(5, 1), result(), True),
])  # fmt: skip
def test_decision_rule(old, new, clean, better):
    assert compare_hunters.decide(old, new, clean) is better


def test_a_run_needs_the_freeze_and_happens_once(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_hunters, "FROZEN", tmp_path / "frozen.txt")
    monkeypatch.setattr(compare_hunters, "SITES", tmp_path)
    with pytest.raises(run.Stop, match="freeze"):
        compare_hunters.play("old-buggy")
    (tmp_path / "frozen.txt").write_text(compare_hunters.fingerprint())
    (tmp_path / "v5-old-buggy").mkdir()
    with pytest.raises(run.Stop, match="happens once"):
        compare_hunters.play("old-buggy")


def make_site(folder, shop, tests):
    """A finished run with these reports: name -> (test, status)."""
    referee.copy_app(shop / "app", folder / "app")
    (folder / "bugs").mkdir()
    findings = []
    for name, (code, status) in tests.items():
        (folder / "bugs" / f"{name}.py").write_text(code)
        findings.append({"id": name, "file": f"{name}.py", "title": name, "status": status, "reason": ""})
    (folder / "results.json").write_text(json.dumps({"status": "finished", "findings": findings}))
    return folder


def test_scoring(tmp_path):
    answer = {n: file.read_text() for n, file in ANSWERS.items()}
    reports = {"a": (answer[2], "open"), "b": (answer[5], "false_alarm"), "c": (WRONG, "false_alarm"), "d": (CORRECT, "false_alarm")}
    score = check_prints.score(make_site(tmp_path / "one", BUGGY, reports))
    assert score["found"] == [2, 5] and len(score["missed"]) == 4  # the judge cannot hide a bug that was found
    assert [text[0] for text in score["false_alarms"]] == ["c", "d"]
    # On the clean shop, a wrong report is a false alarm even if it is right about the other copy.
    score = check_prints.score(make_site(tmp_path / "two", CLEAN, {"a": (answer[2], "false_alarm")}), planted=False)
    assert score["found"] == [] and score["missed"] == [] and len(score["false_alarms"]) == 1


# The loop, with stand-in agents


def test_print_shop_bugs_are_proven_and_fixed(loop):  # noqa: F811
    hunter = run.HUNTER[0]
    names = {n: f"r1_{hunter.replace('-', '_')}_{n}" for n in BUGS}
    loop.prepare(hunter, {f"new_tests/test_{n}.py": file.read_text() for n, file in ANSWERS.items()})
    loop.prepare("judge", {"verdicts.json": [verdict(name, "real") for name in names.values()]})
    parts = {name for bug in BUGS.values() for name, _, _ in bug["edits"]}
    loop.prepare("fixer", {name: (CLEAN / name).read_text() for name in parts})
    loop.run("--demo-prints", "--rounds", "1", team=False)
    assert agents_called(loop) == {hunter, "judge", "fixer"}
    assert loop.status() == dict.fromkeys(names.values(), "fixed")
    assert loop.state["idea"] == (BUGGY / "IDEA.md").read_text().strip()
    prompt = (loop.folder / hunter / "prompt_1.txt").read_text()
    assert "Report at most 15," in prompt and not re.search("planted|buggy", prompt, re.I)
