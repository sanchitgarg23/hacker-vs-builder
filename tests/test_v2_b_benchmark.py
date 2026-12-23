"""v2, Check B: does the benchmark work? Real referee, stand-in agents, no Claude usage."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

import benchmark

ROOT = Path(__file__).resolve().parent.parent
BROKEN = '"""Broken."""\ndef test_x(client):\n    raise ValueError("boom")\n'
PASSES = '"""Not a bug."""\ndef test_x(client):\n    assert client.get("/").status_code == 200\n'
FAILS_EVERYWHERE = '"""No umbrellas."""\ndef test_x(client):\n    assert "umbrella" in client.get("/api/classes").text\n'


def known(number):
    return (benchmark.ANSWERS / "gym/tests" / f"test_bug_{number}.py").read_text()


class StandIn:
    """Writes the prepared tests of a slot and remembers every call."""

    def __init__(self, tests=None, answers=None):
        self.tests, self.answers = tests or {}, answers or {}
        self.calls, self.prompts, self.models, self.lock = Counter(), set(), {}, threading.Lock()

    def __call__(self, agent, prompt, folder, app, slot):
        with self.lock:
            self.calls[app, slot] += 1
            self.prompts.add(prompt)
            text = (folder / ".claude/agents" / f"{agent}.md").read_text()
            self.models[slot] = next(line for line in text.splitlines() if line.startswith("model:"))
            answer = self.answers.get(slot, {})
            if callable(answer):
                answer = answer()
        for number, code in enumerate(self.tests.get(slot, []), 1):
            (folder / "new_tests" / f"test_{number}.py").write_text(code)
        return {"agent": agent, "ok": True, "stop": None, "summary": "", "seconds": 2, "output_tokens": 10, **answer}


@pytest.fixture(autouse=True)
def results(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark, "RESULTS", tmp_path / "results")
    return tmp_path / "results"


def play(agent):
    assert benchmark.run_missing(agent, ["gym"], [1]) == 0
    return {name: r[1] for name, r in benchmark.summarize(["gym"], [1])["setups"].items()}


def test_three_known_bugs_score_three():
    one = play(StandIn({"general-1": [known(1), known(3), known(5)]}))["One agent"]
    assert one["found"] == ["gym-1", "gym-3", "gym-5"]
    assert (one["false_alarms"], one["review"], one["seconds"], one["output_tokens"]) == (0, 0, 2, 10)


def test_duplicates_count_once():
    again = known(2) + "\n# the same problem in other words\n"
    result = play(StandIn({"general-1": [known(2), again], "general-3": [known(2), known(4)]}))
    assert result["One agent"]["found"] == ["gym-2"]
    assert result["Same agent x4"]["found"] == ["gym-2", "gym-4"]
    assert result["Same agent x4"]["false_alarms"] == 0
    assert result["Team"]["found"] == result["One cheap agent"]["found"] == []


def test_false_alarms_and_review():
    result = play(StandIn({"access-hacker": [BROKEN, PASSES, FAILS_EVERYWHERE, known(1)], "bug-finder": [known(5)]}))
    team = result["Team"]
    assert (team["found"], team["false_alarms"], team["review"]) == (["gym-1", "gym-5"], 2, 1)
    assert team["seconds"] == 8 and team["output_tokens"] == 40


def test_only_ten_findings_count():
    play(StandIn({"general-1": [PASSES] * 10 + [known(1)]}))
    entry = benchmark.load("gym", 1, "general-1")
    assert entry["reported"] == 11 and len(entry["findings"]) == 10
    assert all(f["kind"] == "false alarm" for f in entry["findings"])


def test_stopping_and_starting_again_repeats_nothing(results):
    left = iter([{}] * 4)

    def answer():
        try:
            return next(left)
        except StopIteration:
            return {"ok": False, "stop": "Claude usage limit reached"}

    agent = StandIn({"general-1": [known(1)]}, {slot: answer for slot in benchmark.SLOTS})
    with pytest.raises(benchmark.Stop, match="5 of 9 runs are left"):
        benchmark.run_missing(agent, ["gym"], [1], workers=1)
    before = {p: p.read_bytes() for p in results.rglob("run.json")}
    assert len(before) == 4
    second = StandIn()
    assert play(second)["One agent"]["found"] == ["gym-1"]
    assert sum(second.calls.values()) == 5
    assert all(p.read_bytes() == content for p, content in before.items())
    third = StandIn()
    play(third)
    assert not third.calls


def test_ctrl_c_is_not_a_technical_failure(results):
    def interrupt():  # a real Ctrl-C signal; then the agent ends the way a killed agent does
        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(1)
        return {"ok": False, "summary": "no output"}

    # A shell lets background jobs ignore Ctrl-C, so set the normal behaviour for this test.
    earlier = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt):
            benchmark.run_missing(StandIn({}, {"general-3": interrupt}), ["gym"], [1], workers=1)
    finally:
        signal.signal(signal.SIGINT, earlier)
    assert len(list(results.rglob("run.json"))) == 2
    agent = StandIn()
    play(agent)
    assert sum(agent.calls.values()) == 7
    assert not any(benchmark.load("gym", 1, slot)["failures"] for slot in benchmark.SLOTS)


def test_technical_failure_is_noted_and_repeated_but_a_timeout_counts():
    answers = {"general-1": {"ok": False, "summary": "no network"}, "general-2": {"ok": False, "timed_out": True}}
    agent = StandIn({"general-1": [known(1)], "general-2": [known(2)]}, answers)
    assert benchmark.run_missing(agent, ["gym"], [1]) == 1
    second = StandIn({"general-1": [known(3)]})
    result = play(second)
    assert dict(second.calls) == {("gym", "general-1"): 1}
    assert result["One agent"]["found"] == ["gym-3"]
    assert result["Same agent x4"]["found"] == ["gym-2", "gym-3"]
    assert benchmark.load("gym", 1, "general-1")["failures"] == ["no network"]


def test_same_prompt_for_all_and_the_right_models():
    agent = StandIn()
    play(agent)
    assert len(agent.prompts) == 1 and "at most 10" in agent.prompts.pop()
    assert agent.models.pop("general-cheap") == "model: sonnet"
    assert len(agent.models) == 8 and set(agent.models.values()) == {"model: opus"}


def test_chosen_setups_run_only_their_slots_and_count_later():
    agent = StandIn({"general-1": [known(1)]})
    chosen = ["One agent", "One cheap agent"]
    assert benchmark.run_missing(agent, ["gym"], [1], setups=chosen) == 0
    assert dict(agent.calls) == {("gym", "general-1"): 1, ("gym", "general-cheap"): 1}
    assert set(benchmark.summarize(["gym"], [1], chosen)["setups"]) == set(chosen)
    rest = StandIn()
    assert play(rest)["Same agent x4"]["found"] == ["gym-1"]
    assert sum(rest.calls.values()) == 7 and not set(rest.calls) & set(agent.calls)


def test_changed_instructions_are_refused(monkeypatch):
    benchmark.check_frozen()
    benchmark.check_frozen()
    monkeypatch.setattr(benchmark, "MAX_FINDINGS", 11)
    with pytest.raises(benchmark.Stop, match="changed after the first run"):
        benchmark.check_frozen()


def command(folder, *arguments):
    env = {**os.environ, "CLAUDE_BIN": str(ROOT / "tests/fake_claude.py"), "FAKE_DIR": str(folder),
           "HVB_BENCHMARK_RESULTS": str(folder / "results")}  # fmt: skip
    done = subprocess.run([sys.executable, ROOT / "benchmark.py", "--apps", "gym", "--repeats", "1", *arguments],
                          env=env, capture_output=True, text=True, timeout=170)  # fmt: skip
    return done.returncode, done.stdout + done.stderr


def test_usage_limit_stops_the_command_cleanly(tmp_path):
    for agent, _ in benchmark.SLOTS.values():
        (tmp_path / agent).mkdir(exist_ok=True)
        (tmp_path / agent / "error.txt").write_text("You've hit your limit · resets 3pm")
    code, output = command(tmp_path)
    assert code == 1 and "9 of 9 runs are left" in output and "Traceback" not in output
    assert not list((tmp_path / "results").rglob("run.json"))
    for file in tmp_path.glob("*/error.txt"):
        file.unlink()
    code, output = command(tmp_path)
    assert code == 0, output
    assert len(list((tmp_path / "results").rglob("run.json"))) == 9


def test_dry_run_uses_no_claude_and_saves_nothing(tmp_path):
    (tmp_path / "signed_out").touch()
    code, output = command(tmp_path, "--dry-run")
    assert code == 0, output
    assert "DRY RUN" in output and not (tmp_path / "results").exists()
    row = next(line.split() for line in output.splitlines() if line.startswith("Team "))
    assert row[:3] == ["Team", "1", "5.0"]
