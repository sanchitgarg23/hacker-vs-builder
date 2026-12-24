"""v2 hard test, Check A2: are the 12 hidden bugs fair? Uses Docker, no AI."""
import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import benchmark
import referee
from run import prepare_folder

HARD = Path(__file__).resolve().parent.parent / "benchmark/hard"
APP, ANSWERS = HARD / "apps/market", HARD / "answers/market"
BUGS = json.loads((ANSWERS / "bugs.json").read_text())
DECOYS = json.loads((ANSWERS / "decoys.json").read_text())
NUMBERS = range(1, 13)


def site(name):
    return {"clean": ANSWERS / "clean", "buggy": APP}.get(name) or ANSWERS / f"only_bug_{name}_fixed"


@pytest.mark.parametrize("name", ["clean", "buggy"])
def test_feature_tests_pass(name):
    results = referee.judge_many(site(name), referee.feature_tests(APP))
    assert len(results) >= 9
    assert [(r.file, r.result) for r in results if r.result != "pass"] == []


@pytest.mark.parametrize("number", NUMBERS)
def test_answer_test_sees_only_its_own_bug(number):
    names = ["clean", "buggy", *NUMBERS]
    test = ANSWERS / f"tests/test_bug_{number}.py"
    with ThreadPoolExecutor(4) as pool:
        found = dict(zip(names, pool.map(lambda name: referee.judge(site(name), test).result, names)))
    assert found == {name: "pass" if name in ("clean", number) else "fail" for name in names}


def test_list_of_bugs_is_complete():
    assert [bug["number"] for bug in BUGS] == list(NUMBERS)
    kinds = [bug["type"] for bug in BUGS]
    assert [kinds.count(k) for k in ("access", "business", "input", "ordinary")] == [3, 5, 2, 2]
    idea = " ".join((APP / "IDEA.md").read_text().split())
    for bug in BUGS:
        assert len(bug["files"]) >= 3 and len(bug["requests"]) >= 3, bug["title"]
        assert all((APP / "app" / file).is_file() for file in bug["files"]), bug["title"]
        assert " ".join(bug["closest"].split()) in idea, bug["title"]
    assert len(DECOYS) == 8
    assert all(d["looks"] and d["safe"] and all((APP / "app" / f).is_file() for f in d["files"]) for d in DECOYS)


def test_size_of_the_app():
    for app in (ANSWERS / "clean", APP):
        sizes = [len(p.read_text().splitlines()) for p in (app / "app").rglob("*.py")]
        assert 5000 <= sum(sizes) <= 7000 and sum(size > 0 for size in sizes) >= 35


def test_agents_get_nothing_from_the_answers():
    secret = [p.read_text() for p in ANSWERS.glob("tests/*.py")] + [bug["title"] for bug in BUGS]
    secret += [d[key] for d in DECOYS for key in ("looks", "safe")] + [bug["cause"] for bug in BUGS]
    for agent in {agent for agent, _ in benchmark.SLOTS.values()}:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            prepare_folder(folder, APP, agent)
            for file in (p for p in folder.rglob("*") if p.is_file()):
                path = str(file.relative_to(folder))
                assert not file.is_symlink()
                if path not in (f".claude/agents/{agent}.md", "CONTRACT.md"):
                    assert file.read_bytes() == (APP / path).read_bytes()
                text = file.read_text()
                assert not any(s in text for s in secret), path
                assert not re.search(r"benchmark|planted|answer key|decoy|hidden bug", text), path


def test_first_benchmark_is_untouched():
    assert benchmark.fingerprint() == (HARD.parent / "results/frozen.txt").read_text().strip()


def test_hard_mode_uses_its_own_app_limits_and_results(monkeypatch, tmp_path):
    first = benchmark.RESULTS
    for name in ("APPS", "ANSWERS", "RESULTS", "APP_NAMES", "MAX_FINDINGS", "MINUTES"):
        monkeypatch.setattr(benchmark, name, getattr(benchmark, name))
    monkeypatch.setenv("HVB_BENCHMARK_RESULTS", str(tmp_path))
    benchmark.use_hard_test()
    prompts = []

    def agent(name, prompt, folder, app, slot):
        prompts.append(prompt)
        for number in range(1, 18):
            (folder / "new_tests" / f"test_{number}.py").write_text("def test_x():\n    raise ValueError('x')\n")
        return {"agent": name, "ok": True, "stop": None, "summary": "", "seconds": 1, "output_tokens": 1}

    assert benchmark.run_missing(agent, ["market"], [1], setups=["One agent", "One cheap agent"]) == 0
    result = benchmark.summarize(["market"], [1])["setups"]["One agent"][1]
    assert len(prompts) == 2 and len(set(prompts)) == 1 and "15" in prompts[0]
    assert (benchmark.MAX_FINDINGS, benchmark.MINUTES, result["false_alarms"]) == (15, 30, 15)
    assert (tmp_path / "market/repeat_1/general-1/run.json").exists() and benchmark.RESULTS != first
