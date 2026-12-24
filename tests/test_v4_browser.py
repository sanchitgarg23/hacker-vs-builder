"""v4: is the browser referee honest, and does the loop work with the Browser Tester? No Claude usage."""
import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

import browser
import run
from referee import Result
from test_b_loop import CORRECT, REAL_BUG, loop, verdict  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
KEY = ROOT / "answer_key/pages"
sys.path.insert(0, str(KEY))
from bugs import BUGGY, BUGS, CLEAN, PAGE, write_version  # noqa: E402

ANSWERS = {n: KEY / f"tests/test_page_bug_{n}.py" for n in BUGS}
IDS = {n: f"r1_browser_tester_{n}" for n in BUGS}

INVALID = {
    "crash": "def test_x(desktop):\n    raise ValueError('boom')\n",
    "click_runs_into_the_limit": "def test_x(desktop):\n    desktop.locator('#nothing').click(timeout=300)\n",
    "expect_runs_into_the_limit": (
        "from playwright.sync_api import expect\n"
        "def test_x(desktop):\n    expect(desktop.locator('h1')).to_have_text('Other', timeout=300)\n"
    ),
    "limit_turned_into_an_assert": (
        "def test_x(desktop):\n    try:\n        desktop.locator('#nothing').click(timeout=300)\n"
        "    except Exception:\n        assert False\n"
    ),
    "limit_hidden_before_an_assert": (
        "def test_x(desktop):\n    worked = True\n    try:\n        desktop.locator('#nothing').click(timeout=300)\n"
        "    except Exception:\n        worked = False\n    assert worked\n"
    ),
    "skipped": "import pytest\ndef test_x(desktop):\n    pytest.skip('no')\n",
    "no_test": "x = 1\n",
}


@pytest.fixture
def judge_code(tmp_path):
    def judge(code, site=CLEAN, **options):
        file = tmp_path / "test_x.py"
        file.write_text(code)
        return browser.judge_once(site, file, **options)

    return judge


# The browser referee


@pytest.mark.parametrize("name", INVALID)
def test_crashes_and_time_limits_prove_nothing(judge_code, name):
    assert judge_code(INVALID[name]).result == "invalid"


def test_endless_test_is_stopped(judge_code):
    result = judge_code("def test_x(desktop):\n    while True: pass\n", time_limit=8)
    assert result.result == "invalid" and "time limit" in result.detail


def test_site_that_does_not_start_proves_nothing(judge_code, tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app/main.py").write_text("raise SystemExit(1)\n")
    assert judge_code("def test_x(desktop):\n    assert False\n", site=tmp_path).result == "invalid"


def test_plain_assert_decides(judge_code):
    assert judge_code("def test_x(desktop):\n    assert desktop.title() == 'Corner Store'\n").result == "pass"
    assert judge_code("def test_x(desktop):\n    assert desktop.title() == 'Other'\n").result == "fail"


def test_sizes_and_separate_visitors(judge_code):
    code = """
def test_x(desktop, phone, open_page):
    look = "[document.documentElement.clientWidth, navigator.maxTouchPoints > 0]"
    assert desktop.evaluate(look) == [1280, False]
    assert phone.evaluate(look) == [390, True]
    phone.evaluate("localStorage.setItem('a', 'b')")
    assert open_page('phone').evaluate("localStorage.getItem('a')") is None
"""
    assert judge_code(code).result == "pass"


def test_no_internet(judge_code):
    code = """
import socket
def test_x(desktop):
    reached = desktop.evaluate("fetch('https://example.com', {mode: 'no-cors'}).then(() => true, () => false)")
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=3)
        reached = True
    except OSError:
        pass
    assert not reached
"""
    assert judge_code(code).result == "pass"


@pytest.mark.parametrize(
    "kinds, expected",
    [("fail fail fail", "fail"), ("pass pass pass", "pass"), ("invalid invalid invalid", "invalid"),
     ("fail fail pass", "unreliable"), ("pass fail fail", "unreliable"), ("fail invalid fail", "unreliable")],
)  # fmt: skip
def test_three_runs_must_agree(monkeypatch, kinds, expected):
    left = kinds.split()
    monkeypatch.setattr(browser, "WORKERS", 1)
    monkeypatch.setattr(browser, "judge_once", lambda site, file: Result(file.name, left.pop(0)))
    assert [r.result for r in browser.judge_many(CLEAN, [Path("test_x.py")])] == [expected]
    assert left == []


# The planted bugs


def test_buggy_store_is_the_clean_store_with_3_bugs(tmp_path):
    write_version(tmp_path / "again", BUGS)
    for file in (p for p in CLEAN.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        name = file.relative_to(CLEAN)
        assert (BUGGY / name).read_bytes() == (tmp_path / "again" / name).read_bytes()
        assert ((BUGGY / name).read_bytes() == file.read_bytes()) == (str(name) != PAGE)


@pytest.mark.parametrize("number", BUGS)
def test_answer_test_sees_only_its_own_bug(tmp_path, number):
    write_version(tmp_path / "only_fixed", [n for n in BUGS if n != number])
    write_version(tmp_path / "only_bug", [number])
    results = [browser.judge_many(site, [ANSWERS[number]])[0].result
               for site in (BUGGY, tmp_path / "only_bug", CLEAN, tmp_path / "only_fixed")]  # fmt: skip
    assert results == ["fail", "fail", "pass", "pass"]


def test_ordinary_tests_do_not_see_the_page_bugs():
    for site in (BUGGY, CLEAN):
        files = [*run.referee.feature_tests(site), browser.PAGE_TEST]
        assert {r.result for r in run.judge_tests(site, files)} == {"pass"}


# The loop, with stand-in agents


def test_page_bugs_are_proven_and_fixed(loop):  # noqa: F811
    tests = {f"new_tests/test_{n}.py": file.read_text() for n, file in ANSWERS.items()}
    loop.prepare("browser-tester", {**tests, "new_tests/test_4.py": INVALID["limit_hidden_before_an_assert"]})
    loop.prepare("judge", {"verdicts.json": [verdict(name, "real") for name in IDS.values()]})
    loop.prepare("fixer", {PAGE: (CLEAN / PAGE).read_text()})
    loop.run("--demo-pages", "--rounds", "1", team=False)
    status = loop.status()
    assert status.pop("r1_browser_tester_4") == "false_alarm"
    assert status == dict.fromkeys(IDS.values(), "fixed")
    assert (loop.site / PAGE).read_text() == (CLEAN / PAGE).read_text()
    assert loop.state["features"]["test_page.py"] == "pass"
    assert (loop.folder / "browser-tester/files_1.txt").read_text().split("\n") == [
        ".claude/agents/browser-tester.md", "BROWSER.md",
    ]  # fmt: skip
    prompt = (loop.folder / "browser-tester/prompt_1.txt").read_text()
    assert "Report at most 8," in prompt and "planted" not in prompt.lower() and "buggy" not in prompt.lower()
    for agent in ("judge", "fixer"):
        assert "BROWSER.md" in (loop.folder / agent / "files_1.txt").read_text()
        assert "BROWSER.md explains" in (loop.folder / agent / "prompt_1.txt").read_text()


def test_repair_that_breaks_the_page_is_thrown_away(loop):  # noqa: F811
    loop.prepare("browser-tester", {"new_tests/test_1.py": ANSWERS[2].read_text()})
    loop.prepare("judge", {"verdicts.json": [verdict(IDS[1], "real")]})
    broken = (CLEAN / PAGE).read_text().replace("showOrders().catch", "nothing.here(); showOrders().catch")
    loop.prepare("fixer", {PAGE: broken})
    loop.run("--demo-pages", "--rounds", "1", team=False)
    assert loop.status() == {IDS[1]: "open"}
    assert loop.state["repairs"][0]["reason"] == "it broke test_page.py"
    assert (loop.site / PAGE).read_text() == (BUGGY / PAGE).read_text()


def test_browser_option_adds_the_tester_to_the_hunter(loop):  # noqa: F811
    loop.prepare("hunter", {"new_tests/test_1.py": REAL_BUG})
    loop.prepare("browser-tester", {"new_tests/test_1.py": "def test_x(desktop):\n    assert desktop.title() != ''\n"})
    loop.error("judge", "You've hit your session limit · resets 8pm")
    loop.run("--demo", "--rounds", "1", "--browser", team=False, code=1)
    assert loop.status() == {"r1_hunter_1": "proven", IDS[1]: "false_alarm"}
    assert f'--continue "{loop.site}" --browser\n' in loop.output
    assert "BROWSER.md" not in (loop.folder / "hunter/files_1.txt").read_text()


# The tool of the Browser Tester


def test_browser_tool_shows_the_site_and_tries_tests(tmp_path):
    (tmp_path / "new_tests").mkdir()
    (tmp_path / "new_tests/test_1.py").write_text(ANSWERS[2].read_text())
    (tmp_path / "secret.py").write_text("def test_x(): pass")
    calls = [
        ("initialize", {"protocolVersion": "2025-06-18"}),
        ("tools/list", {}),
        ("tools/call", {"name": "use_site", "arguments": {"steps": "print(page.title())\nshot()\nprint(1/0)", "size": "phone"}}),
        ("tools/call", {"name": "try_test", "arguments": {"file": "test_1.py"}}),
        ("tools/call", {"name": "try_test", "arguments": {"file": "../secret.py"}}),
        ("tools/call", {"name": "use_site", "arguments": {"steps": "", "size": "watch"}}),
    ]
    lines = [json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})]
    lines += [json.dumps({"jsonrpc": "2.0", "id": n, "method": m, "params": p}) for n, (m, p) in enumerate(calls)]
    done = subprocess.run([sys.executable, ROOT / "browser_tool.py", BUGGY, tmp_path, tmp_path / "log.jsonl"],
                          input="\n".join(lines), capture_output=True, text=True, timeout=150)  # fmt: skip
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert [a["id"] for a in answers] == list(range(6)), done.stderr
    results = [a["result"] for a in answers]
    assert [t["name"] for t in results[1]["tools"]] == ["use_site", "try_test"]
    words, picture = results[2]["content"]
    assert "Corner Store" in words["text"] and "ZeroDivisionError" in words["text"]
    assert base64.b64decode(picture["data"]).startswith(b"\xff\xd8")
    assert results[3]["content"][0]["text"].startswith("fail")
    assert [r["isError"] for r in results[2:]] == [False, False, True, True]
    assert len((tmp_path / "log.jsonl").read_text().splitlines()) == 4


def test_only_the_browser_tester_gets_the_browser(monkeypatch, tmp_path):
    """The other agents are started exactly as before."""
    commands = []

    class Process:
        pid, returncode = 0, 0

        def __init__(self, command, **_):
            commands.append(command)

        def communicate(self, *_, **__):
            return json.dumps({"result": "done"}), ""

    monkeypatch.setattr(run.subprocess, "Popen", Process)
    run.call_agent("claude", "hunter", "", tmp_path)
    more = run.browser_options(tmp_path, tmp_path, tmp_path / "log")
    run.call_agent("claude", "browser-tester", "", tmp_path, more=more)
    assert commands[0][-2:] == ["--output-format", "json"] and "--mcp-config" not in commands[0]
    assert commands[1][: len(commands[0])] == ["hunter" == c and "browser-tester" or c for c in commands[0]]
    assert commands[1][commands[1].index("--allowedTools") + 1] == run.BROWSER_TOOLS
