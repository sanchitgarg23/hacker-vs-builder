"""v2, Check A: are the hidden bugs fair? Uses Docker, no AI."""
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import benchmark
import referee
from run import prepare_folder

APPS, ANSWERS = benchmark.APPS, benchmark.ANSWERS


def bugs_of(app):
    return json.loads((ANSWERS / app / "bugs.json").read_text())


@pytest.mark.parametrize("app", benchmark.APP_NAMES)
def test_feature_tests_pass_on_clean_and_buggy(app):
    assert (APPS / app / "tests").is_dir()
    for site in (ANSWERS / app / "clean", APPS / app):
        results = referee.judge_many(site, referee.feature_tests(APPS / app))
        assert len(results) >= 3
        assert [(r.file, r.result) for r in results if r.result != "pass"] == [], results


@pytest.mark.parametrize("app", benchmark.APP_NAMES)
def test_every_answer_test_sees_only_its_own_bug(app):
    numbers = [bug["number"] for bug in bugs_of(app)]
    assert numbers == [1, 2, 3, 4, 5]
    sites = {"clean": ANSWERS / app / "clean", "buggy": APPS / app}
    sites.update({n: ANSWERS / app / f"only_bug_{n}_fixed" for n in numbers})
    jobs = [(site, n) for site in sites for n in numbers]
    with ThreadPoolExecutor(3) as pool:
        judged = pool.map(lambda j: referee.judge(sites[j[0]], ANSWERS / app / f"tests/test_bug_{j[1]}.py"), jobs)
        found = {job: result.result for job, result in zip(jobs, judged)}
    expected = {(site, n): "pass" if site in ("clean", n) else "fail" for site, n in jobs}
    assert found == expected


def test_the_mix_of_bugs():
    bugs = [bug for app in benchmark.APP_NAMES for bug in bugs_of(app)]
    count = lambda key, value: sum(bug[key] == value for bug in bugs)
    assert [count("type", t) for t in ("access", "business", "input", "ordinary")] == [6, 6, 4, 4]
    assert [count("difficulty", d) for d in ("easy", "medium", "hard")] == [5, 9, 6]
    assert sum(len(bug["files"]) > 1 for bug in bugs) >= 8
    for app in benchmark.APP_NAMES:
        lines = [len(p.read_text().splitlines()) for p in (APPS / app / "app").glob("*.py")]
        assert 800 <= sum(lines) <= 1500 and len(lines) > 3


@pytest.mark.parametrize("app", benchmark.APP_NAMES)
def test_agents_get_nothing_from_the_answers(app):
    secret = [p.read_text() for p in ANSWERS.glob("*/tests/*.py")]
    secret += [(ANSWERS / "bugs.py").read_text(), (ANSWERS / app / "bugs.json").read_text()]
    for agent in {agent for agent, _ in benchmark.SLOTS.values()}:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            prepare_folder(folder, APPS / app, agent)
            files = [p for p in folder.rglob("*") if p.is_file()]
            allowed = {f".claude/agents/{agent}.md", "CONTRACT.md"}
            for file in files:
                path = str(file.relative_to(folder))
                assert not file.is_symlink()
                if path not in allowed:  # everything else is exactly the buggy app and its feature tests
                    assert file.read_bytes() == (APPS / app / path).read_bytes()
                text = file.read_text()
                assert text not in secret
                assert "benchmark" not in text and "planted" not in text and "answers" not in text
            assert not list((folder / "new_tests").iterdir())
