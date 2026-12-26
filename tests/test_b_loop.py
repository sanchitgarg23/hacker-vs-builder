"""Test B: does the loop work? Real referee, stand-in agents, no Claude usage.

The first tests use the team of four, as in v1. The last ones use the one hunter that is the default now.
"""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEMO_MAIN = (ROOT / "demo_store/app/main.py").read_text()
DEMO_PAGE = (ROOT / "demo_store/app/static/index.html").read_text()
FIXED_MAIN = (ROOT / "answer_key/fixed_store/app/main.py").read_text()
REAL_BUG = (ROOT / "answer_key/test_answer.py").read_text()
CRASH = '"""This test crashes."""\ndef test_x(client):\n    raise ValueError("boom")\n'
PICKY = '"""The store sells no umbrellas."""\ndef test_x(client):\n    assert "umbrella" in client.get("/api/products").text\n'
CORRECT = '"""Orders do not need login."""\ndef test_x(client):\n    assert client.get("/api/orders").status_code == 401\n'
BREAKS_LOGIN = FIXED_MAIN.replace('raise HTTPException(401, "Wrong email or password")', "pass").replace(
    'if user is None or not hmac.compare_digest(given, user["password_hash"]):', "if True: raise HTTPException(401)\n        if False:"
)
assert BREAKS_LOGIN != FIXED_MAIN
FIRST = "r1_access_hacker_1"


def verdict(finding, choice, **more):
    return {"id": finding, "verdict": choice, "reason": "because", **more}


@pytest.fixture
def loop(tmp_path):
    fake, sites = tmp_path / "fake", tmp_path / "sites"
    fake.mkdir()

    class Loop:
        folder = fake
        environment = {}

        def prepare(self, agent, files, call="any"):
            for name, content in files.items():
                target = fake / agent / str(call) / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content if isinstance(content, str) else json.dumps(content))

        def error(self, agent, text):
            (fake / agent).mkdir(exist_ok=True)
            (fake / agent / "error.txt").write_text(text)

        def run(self, *arguments, code=0, team=True):
            arguments += ("--team",) if team else ()
            env = {**os.environ, "CLAUDE_BIN": str(ROOT / "tests/fake_claude.py"), "FAKE_DIR": str(fake),
                   "HVB_SITES": str(sites), **self.environment}  # fmt: skip
            done = subprocess.run(
                [sys.executable, ROOT / "run.py", *arguments], env=env, capture_output=True, text=True, timeout=170
            )
            self.output = done.stdout + done.stderr
            assert done.returncode == code, self.output
            found = [p for p in sites.glob("*") if p.is_dir()] if sites.exists() else []
            self.site = found[0] if found else None
            self.state = json.loads((self.site / "results.json").read_text()) if found else None
            return self.state

        def status(self):
            return {f["id"]: f["status"] for f in self.state["findings"]}

        def main(self):
            return (self.site / "app/main.py").read_text()

    return Loop()


def test_real_bug_is_accepted_and_fixed(loop):
    loop.prepare("access-hacker", {"new_tests/test_1.py": REAL_BUG})
    loop.prepare("judge", {"verdicts.json": [verdict(FIRST, "real")]})
    loop.prepare("fixer", {"app/main.py": FIXED_MAIN})
    loop.run("--demo", "--rounds", "1")
    assert loop.status() == {FIRST: "fixed"}
    assert loop.state["status"] == "finished"
    assert loop.main() == FIXED_MAIN
    # Both versions are kept, so the hack can be watched later.
    kept = loop.site / "replay" / loop.state["findings"][0]["versions"]
    assert (kept / "new/app/main.py").read_text() == FIXED_MAIN != (kept / "old/app/main.py").read_text()
    report = (loop.site / "report.html").read_text()
    assert "<dt>Bugs fixed</dt><dd>1</dd>" in report and "http-equiv='refresh'" not in report


def test_unproven_and_rejected_findings_are_false_alarms(loop):
    loop.prepare("bug-finder", {"new_tests/test_1.py": CRASH, "new_tests/test_2.py": PICKY, "new_tests/test_3.py": CORRECT})
    loop.prepare("judge", {"verdicts.json": [verdict("r1_bug_finder_2", "not_real")]})
    loop.run("--demo", "--rounds", "1")
    assert set(loop.status().values()) == {"false_alarm"}
    assert [f["referee"] for f in loop.state["findings"]] == ["invalid", "fail", "pass"]
    # Only the proven one reached the judge, and nothing reached the fixer.
    assert "r1_bug_finder_1" not in (loop.folder / "judge/prompt_1.txt").read_text()
    assert not (loop.folder / "fixer").exists()


def test_repair_that_breaks_login_is_thrown_away(loop):
    loop.prepare("access-hacker", {"new_tests/test_1.py": REAL_BUG})
    loop.prepare("judge", {"verdicts.json": [verdict(FIRST, "real")]})
    # The fixer also tries to weaken the tests. That must not help.
    cheat = "def test_x(): pass"
    loop.prepare("fixer", {"app/main.py": BREAKS_LOGIN, "tests/test_accounts.py": cheat, f"bugs/test_{FIRST}.py": cheat})
    loop.run("--demo", "--rounds", "1")
    assert loop.status() == {FIRST: "open"}
    assert loop.main() == DEMO_MAIN
    assert [r["kept"] for r in loop.state["repairs"]] == [False, False]
    assert "test_accounts.py" in loop.state["repairs"][0]["reason"]
    assert "This is what broke" in (loop.folder / "fixer/prompt_2.txt").read_text()
    assert (loop.site / "tests/test_accounts.py").read_text() != cheat
    assert set(loop.state["features"].values()) == {"pass"}


def test_second_repair_can_succeed(loop):
    loop.prepare("access-hacker", {"new_tests/test_1.py": REAL_BUG})
    loop.prepare("judge", {"verdicts.json": [verdict(FIRST, "real")]})
    loop.prepare("fixer", {"app/main.py": BREAKS_LOGIN}, call=1)
    loop.prepare("fixer", {"app/main.py": FIXED_MAIN}, call=2)
    loop.run("--demo", "--rounds", "1")
    assert loop.status() == {FIRST: "fixed"}
    assert [r["kept"] for r in loop.state["repairs"]] == [False, True]


def test_hacker_cannot_change_the_site(loop):
    sabotage = {"app/main.py": DEMO_MAIN.replace("Depends(current_user)", "1"), "new_tests/test_1.py": CORRECT}
    loop.prepare("access-hacker", {**sabotage, "tests/test_store.py": "", "new_tests/conftest.py": "boom("})
    loop.run("--demo", "--rounds", "1")
    assert loop.main() == DEMO_MAIN
    assert (loop.site / "tests/test_store.py").read_text() == (ROOT / "demo_store/tests/test_store.py").read_text()
    # On the sabotaged copy this test would fail. On the real site it passes.
    assert loop.status() == {FIRST: "false_alarm"}


def test_docker_off_and_signed_out_messages_are_clear(loop):
    loop.environment = {"DOCKER_HOST": "unix:///nothing/here.sock"}
    loop.run("--demo", code=1)
    assert loop.output.strip().startswith("Stopped: Docker is not running. Start Docker Desktop")
    loop.environment = {}
    (loop.folder / "signed_out").touch()
    loop.run("--demo", code=1)
    assert loop.output.strip().startswith("Stopped: Claude is signed out.")
    assert loop.site is None


def test_usage_limit_stops_cleanly_and_continue_goes_on(loop):
    loop.prepare("access-hacker", {"new_tests/test_1.py": REAL_BUG}, call=1)
    loop.error("judge", "You've hit your session limit · resets 8pm")
    loop.run("--demo", "--rounds", "1", code=1)
    assert loop.state["status"] == "stopped" and "usage limit" in loop.state["message"]
    assert loop.status() == {FIRST: "proven"}
    (loop.folder / "judge/error.txt").unlink()
    loop.prepare("judge", {"verdicts.json": [verdict(FIRST, "real")]})
    loop.prepare("fixer", {"app/main.py": FIXED_MAIN})
    loop.run("--continue", str(loop.site), "--rounds", "1")
    assert loop.status() == {FIRST: "fixed"}
    assert loop.state["round"] == 2


def test_builder_gets_a_second_try_and_limits_hold(loop):
    tests = {f"tests/{p.name}": p.read_text() for p in (ROOT / "demo_store/tests").glob("test_*.py")}
    loop.prepare("builder-v6", {"app/main.py": BREAKS_LOGIN, "app/static/index.html": DEMO_PAGE, **tests}, call=1)
    loop.prepare("builder-v6", {"app/main.py": DEMO_MAIN}, call=2)
    loop.prepare("access-hacker", {"new_tests/test_1.py": REAL_BUG})
    loop.prepare("logic-hacker", {f"new_tests/test_{n}.py": CORRECT for n in range(1, 7)})
    loop.prepare("input-hacker", {"new_tests/test_1.py": REAL_BUG})
    loop.prepare("judge", {"verdicts.json": "not json"}, call=1)
    both = [verdict(FIRST, "real"), verdict("r1_input_hacker_1", "duplicate", duplicate_of=FIRST)]
    loop.prepare("judge", {"verdicts.json": both}, call=2)
    loop.prepare("fixer", {"app/main.py": FIXED_MAIN})
    loop.run("A store", "--rounds", "1")
    assert "test_contract.py" in (loop.folder / "builder-v6/prompt_2.txt").read_text()
    status = loop.status()
    assert sum(name.startswith("r1_logic") for name in status) == 4
    assert status[FIRST] == "fixed" and status["r1_input_hacker_1"] == "duplicate"


def test_agents_never_see_the_answer_key(loop):
    loop.prepare("access-hacker", {"new_tests/test_1.py": CORRECT})
    loop.run("--demo", "--rounds", "1")
    files = (loop.folder / "access-hacker/files_1.txt").read_text().split("\n")
    assert files == [
        ".claude/agents/access-hacker.md", "CONTRACT.md", "app/main.py", "app/static/index.html",
        "tests/test_accounts.py", "tests/test_store.py",
    ]  # fmt: skip
    assert "planted" not in (loop.folder / "access-hacker/prompt_1.txt").read_text().lower()


HUNTERS = "r1_hunter_1"


def agents_called(loop):
    return {folder.name for folder in loop.folder.iterdir() if list(folder.glob("prompt_*.txt"))}


def test_one_hunter_is_the_default(loop):
    loop.prepare("hunter", {"new_tests/test_1.py": REAL_BUG, **{f"new_tests/test_{n}.py": CORRECT for n in range(2, 18)}})
    loop.prepare("judge", {"verdicts.json": [verdict(HUNTERS, "real")]})
    loop.prepare("fixer", {"app/main.py": FIXED_MAIN})
    loop.run("--demo", "--rounds", "1", team=False)
    assert agents_called(loop) == {"hunter", "judge", "fixer"}
    status = loop.status()
    assert status.pop(HUNTERS) == "fixed" and loop.main() == FIXED_MAIN
    assert list(status.values()) == ["false_alarm"] * 14  # 15 of the 17 reported problems count
    assert "Report at most 15," in (loop.folder / "hunter/prompt_1.txt").read_text()
    files = (loop.folder / "hunter/files_1.txt").read_text().split("\n")
    assert [f for f in files if f.startswith(".claude")] == [".claude/agents/hunter.md"]


def test_team_option_calls_the_four_specialists(loop):
    loop.run("--demo", "--rounds", "1")
    assert agents_called(loop) == {"access-hacker", "input-hacker", "logic-hacker", "bug-finder"}
    assert "Report at most 4," in (loop.folder / "access-hacker/prompt_1.txt").read_text()


def test_stop_message_keeps_the_choice(loop):
    loop.error("hunter", "You've hit your session limit · resets 8pm")
    loop.run("--demo", code=1, team=False)
    assert f'--continue "{loop.site}"\n' in loop.output
    loop.error("bug-finder", "You've hit your session limit · resets 8pm")
    loop.run("--continue", str(loop.site), code=1)
    assert f'--continue "{loop.site}" --team\n' in loop.output


def test_hunter_has_the_general_hunters_instructions():
    general, hunter = ((ROOT / f".claude/agents/{name}.md").read_text() for name in ("general-hunter", "hunter"))
    assert hunter == general.replace("name: general-hunter", "name: hunter").replace("model: opus", "model: sonnet")


def test_everybody_gets_the_rules_of_a_new_site_but_not_of_a_demo(loop):
    files = {"app/main.py": DEMO_MAIN, "app/static/index.html": DEMO_PAGE,
             "tests/test_shop.py": "def test_page(client):\n    assert client.get('/').status_code == 200\n"}  # fmt: skip
    loop.prepare("builder-v6", files)
    loop.prepare("hunter", {"new_tests/test_1.py": REAL_BUG}, call=1)
    loop.prepare("judge", {"verdicts.json": [verdict("r1_hunter_1", "real")]})
    loop.prepare("fixer", {"app/main.py": FIXED_MAIN})
    state = loop.run("A small shop", "--rounds", "1", team=False)
    assert loop.status() == {"r1_hunter_1": "fixed"}
    assert state["idea"] == "A small shop"
    for agent in ("builder-v6", "hunter", "judge", "fixer"):
        prompt = (loop.folder / agent / "prompt_1.txt").read_text()
        assert "A small shop\n\n" + state["rules"] in prompt and "6-digit code" in prompt, agent


def test_a_demo_has_no_added_rules(loop):
    state = loop.run("--demo", "--rounds", "1", team=False)
    assert state["rules"] == ""
    assert "6-digit code" not in (loop.folder / "hunter/prompt_1.txt").read_text()


SMALL_TEST = "def test_page(client):\n    assert client.get('/').status_code == 200\n"


def finished_site(loop, main=None):
    """A site that the stand-in Builder made, without an attack that finds anything."""
    loop.prepare("builder-v6", {"app/main.py": main or FIXED_MAIN, "app/static/index.html": DEMO_PAGE, "NEEDS.md": "- Orders can be repeated\n",
                                "app/google_login.py": "raise SystemExit('changed')", "tests/test_shop.py": SMALL_TEST}, call=1)  # fmt: skip
    return loop.run("A small shop", "--rounds", "1", team=False)


def test_the_site_promises_what_it_needs_and_keeps_the_supplied_part(loop):
    state = finished_site(loop)
    assert state["needs"] == "- Orders can be repeated"
    assert "The site promises to do all of this:\n- Orders can be repeated" in (loop.folder / "hunter/prompt_1.txt").read_text()
    assert (loop.site / "app/google_login.py").read_text() == (ROOT / "site_parts/google_login.py").read_text()


def test_owner_can_change_a_site_and_new_sites_remember_it(loop):
    finished_site(loop)
    page = DEMO_PAGE.replace("</title>", " 2</title>")
    loop.prepare("builder-v6", {"app/static/index.html": page, "tests/test_new.py": SMALL_TEST}, call=2)
    state = loop.run("--continue", str(loop.site), "--change", "The look is\nboring", "--remember", "--rounds", "1", team=False)
    assert (state["changes"], state["change"]) == (["The look is\nboring"], "")
    assert (loop.site / "app/static/index.html").read_text() == page
    assert {f.name for f in (loop.site / "tests").glob("*.py")} == {"test_shop.py", "test_new.py"}
    assert "- The look is boring" in (loop.folder / "hunter/prompt_2.txt").read_text()
    assert json.loads((loop.site.parent / "lessons.json").read_text()) == ["The look is\nboring"]


def test_a_change_that_loses_the_owners_data_is_thrown_away(loop):
    finished_site(loop)
    (loop.site / "data").mkdir()
    sqlite3.connect(loop.site / "data/site.db").executescript("CREATE TABLE users(id INTEGER PRIMARY KEY, other TEXT)")
    before = loop.main()
    loop.prepare("builder-v6", {"app/main.py": FIXED_MAIN + "\n# new\n"}, call="any")
    state = loop.run("--continue", str(loop.site), "--change", "More", "--rounds", "1", team=False, code=1)
    assert "saved data" in loop.output and loop.main() == before
    assert (state["change"], state.get("changes")) == ("More", None)


def test_a_change_needs_a_site_and_a_text(loop):
    loop.run("A shop", "--change", "More", code=2)
    loop.run("--continue", "sites/x", "--change", " ", code=2)
