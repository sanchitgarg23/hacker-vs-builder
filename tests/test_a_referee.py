"""Test A: is the referee honest? Uses Docker, no AI."""
import subprocess
import textwrap
import uuid
from pathlib import Path

import pytest

import referee

ROOT = Path(referee.__file__).parent
DEMO = ROOT / "demo_store"
FIXED = ROOT / "answer_key" / "fixed_store"
ANSWER = ROOT / "answer_key" / "test_answer.py"


def results(site, files, **options):
    return {r.file: r.result for r in referee.judge_many(site, files, **options)}


@pytest.fixture
def write(tmp_path):
    def make(code, name="test_x.py"):
        file = tmp_path / name
        file.write_text(textwrap.dedent(code))
        return file

    return make


def test_demo_features_pass():
    found = results(DEMO, referee.feature_tests(DEMO))
    assert found == {"test_contract.py": "pass", "test_accounts.py": "pass", "test_store.py": "pass"}


def test_answer_test_fails_on_demo():
    result = referee.judge(DEMO, ANSWER)
    assert result.result == "fail", result.detail
    assert "assert 200 in (403, 404)" in result.detail


def test_fixed_copy_passes_everything():
    files = [ANSWER, *referee.feature_tests(DEMO)]
    assert set(results(FIXED, files).values()) == {"pass"}


@pytest.mark.parametrize(
    "code",
    [
        "def test_crash(client):\n    raise ValueError('boom')",
        "import not_a_real_package\ndef test_x(): assert False",
        "def test_x(:",
        "def helper(): assert False",
        "import pytest\n@pytest.mark.skip\ndef test_x(): assert False",
        "import pytest\n@pytest.mark.xfail\ndef test_x(): assert False",
        "import os\ndef test_x(): os._exit(1)",
        "import pytest\n@pytest.fixture\ndef f(): assert False\ndef test_x(f): pass",
        "def test_a(): assert False\ndef test_b(): raise ValueError('boom')",
    ],
    ids=["crash", "import", "syntax", "no-test", "skip", "xfail", "exit", "fixture", "mixed"],
)
def test_broken_tests_are_invalid(write, code):
    assert referee.judge(DEMO, write(code)).result == "invalid"


@pytest.mark.parametrize("stubborn", ["", "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)"])
def test_endless_test_is_invalid_and_stopped(write, stubborn, monkeypatch):
    prefix = f"hvb-endless-{uuid.uuid4().hex[:8]}-"  # so other running tests don't matter
    monkeypatch.setattr(referee, "CONTAINER_PREFIX", prefix)
    file = write(f"import time\n{stubborn}\ndef test_forever():\n    while True: time.sleep(0.1)")
    result = referee.judge(DEMO, file, time_limit=5)
    assert result.result == "invalid"
    assert "time limit" in result.detail
    left = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "name=" + prefix], capture_output=True, text=True
    )
    assert left.returncode == 0 and left.stdout.strip() == ""


INTERNET = """
    import socket
    def test_no_internet():
        reached = []
        for address in [("1.1.1.1", 443), ("8.8.8.8", 53), ("pypi.org", 443)]:
            try:
                socket.create_connection(address, timeout=4).close()
                reached.append(address)
            except OSError:
                pass
        assert reached == []
"""


def test_no_internet(write):
    file = write(INTERNET)
    result = referee.judge(DEMO, file)
    assert result.result == "pass", result.detail
    # Control: the same test does reach the internet when Docker's network is on.
    control = subprocess.run(
        ["docker", "run", "--rm", "-v", f"{file}:/t/test_x.py:ro", referee.image_name(),
         "python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "/t/test_x.py"],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert control.returncode == 1 and "1 failed" in control.stdout, control.stdout


def test_agent_conftest_is_ignored(tmp_path):
    site = tmp_path / "site"
    referee.copy_app(DEMO / "app", site / "app")
    (site / "tests").mkdir()
    cheat = "import os\nos._exit(0)\n"
    (site / "tests" / "conftest.py").write_text(cheat)
    (site / "app" / "conftest.py").write_text(cheat)
    (site / "conftest.py").write_text(cheat)
    assert referee.judge(site, ANSWER).result == "fail"
