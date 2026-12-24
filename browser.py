"""The browser referee: plain code, no AI. Runs a browser test 3 times against a site, in a sealed Docker container.

Command line: python browser.py SITE_FOLDER TEST_FILE [TEST_FILE ...]
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import referee
from referee import DockerProblem, Result

HERE = Path(__file__).resolve().parent
FILES = HERE / "browser_files"
PAGE_TEST = FILES / "test_page.py"
RULES = HERE / "BROWSER.md"
TIME_LIMIT = 60
RUNS = 3
WORKERS = 3


def image_name():
    content = (FILES / "Dockerfile").read_bytes() + (HERE / "requirements.txt").read_bytes()
    return "hvb-browser:" + hashlib.sha256(content).hexdigest()[:12]


def is_ready():
    return referee.docker("image", "inspect", image_name()).returncode == 0


def prepare():
    """Check Docker and build the browser image if it does not exist yet. Only this step uses the internet."""
    referee.check_docker()
    image = image_name()
    if is_ready():
        return image
    with tempfile.TemporaryDirectory() as folder:
        shutil.copy(FILES / "Dockerfile", folder)
        shutil.copy(HERE / "requirements.txt", folder)
        built = referee.docker("build", "-q", "-t", image, folder, timeout=1800)
    if built.returncode != 0:
        raise DockerProblem("Could not build the browser image:\n" + built.stderr[-2000:])
    return image


def run_sealed(site, files, command, time_limit):
    """Run a command next to a copy of the site. Returns the exit code, the output and the files it made."""
    image = prepare()
    name = referee.CONTAINER_PREFIX + "browser-" + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="hvb-browser-") as folder:
        work, out = Path(folder).resolve() / "work", Path(folder).resolve() / "out"
        work.mkdir()
        out.mkdir()
        referee.copy_app(Path(site) / "app", work / "app")
        for target, content in files.items():
            (work / target).parent.mkdir(exist_ok=True)
            (work / target).write_bytes(content)
        try:
            run = subprocess.run(
                ["docker", "run", "--rm", "--init", "--name", name, "--network", "none",
                 "--memory", "1g", "--memory-swap", "1g", "--cpus", "2", "--pids-limit", "256",
                 "--read-only", "--tmpfs", "/tmp:size=512m",
                 "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                 "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
                 "--volume", f"{work}:/work:ro", "--volume", f"{out}:/out",
                 image, "timeout", "--kill-after=2", str(time_limit), "python", *command],
                capture_output=True, text=True, errors="replace", timeout=time_limit + 30,
            )  # fmt: skip
            code, output = run.returncode, run.stdout + run.stderr
        except subprocess.TimeoutExpired:
            code, output = 124, ""
        finally:
            referee.docker("rm", "--force", name)
        if code == 125:
            raise DockerProblem("Docker could not start the browser container:\n" + output[-2000:])
        return code, output, {p.name: p.read_bytes() for p in sorted(out.iterdir()) if p.is_file() and not p.is_symlink()}


def judge_once(site, test_file, time_limit=TIME_LIMIT):
    """Run one browser test once and return pass, fail or invalid."""
    test_file = Path(test_file)
    files = {
        "conftest.py": (referee.FILES / "conftest.py").read_bytes(),
        "pytest.ini": (referee.FILES / "pytest.ini").read_bytes(),
        "browser_fixtures.py": (FILES / "browser_fixtures.py").read_bytes(),
        "tests/test_file.py": test_file.read_bytes(),
    }
    command = ["-m", "pytest", "-c", "/work/pytest.ini", "-p", "browser_fixtures", "tests/test_file.py"]
    code, output, made = run_sealed(site, files, command, time_limit)
    if code in (124, 137):
        return Result(test_file.name, "invalid", f"Stopped: over the {time_limit} second time limit or out of memory.")
    try:
        outcomes = json.loads(made["result.json"])
    except (KeyError, ValueError):
        referee.check_docker()  # Docker going away must not look like a broken test.
        return Result(test_file.name, "invalid", "The test run crashed.\n" + output[-3000:])
    return Result(test_file.name, *referee.combine(outcomes))


def agree(results):
    """One result for several runs of the same test. Different results prove nothing."""
    kinds = [r.result for r in results]
    if len(set(kinds)) == 1:
        return Result(results[0].file, kinds[0], f"{len(kinds)} of {len(kinds)} runs: {kinds[0]}\n{results[0].detail}")
    detail = "\n\n".join(f"Run {n}: {r.result}\n{r.detail[-1500:]}" for n, r in enumerate(results, 1))
    return Result(results[0].file, "unreliable", f"The runs differ: {', '.join(kinds)}\n\n{detail}")


def judge_many(site, test_files):
    """Judge each file with 3 separate runs. Results come back in the same order."""
    if not test_files:
        return []
    prepare()
    with ThreadPoolExecutor(WORKERS) as pool:
        runs = [[pool.submit(judge_once, site, file) for _ in range(RUNS)] for file in test_files]
        return [agree([run.result() for run in three]) for three in runs]


def visit(site, steps, size):
    """Do a visitor's steps on a fresh copy of the site. Returns the printed text and the pictures."""
    files = {
        "browser_fixtures.py": (FILES / "browser_fixtures.py").read_bytes(),
        "visit.py": (FILES / "visit.py").read_bytes(),
        "steps.py": steps.encode(),
        "size.txt": size.encode(),
    }
    code, output, made = run_sealed(site, files, ["visit.py"], TIME_LIMIT)
    if code in (124, 137):
        output += f"\nStopped: over the {TIME_LIMIT} second time limit or out of memory."
    return output[-8000:], [content for name, content in made.items() if name.endswith(".jpg")]


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        results = judge_many(sys.argv[1], sys.argv[2:])
    except DockerProblem as problem:
        sys.exit(str(problem))
    for item in results:
        print(f"{item.result:10} {item.file}")
        if item.result != "pass":
            print("    " + item.detail.replace("\n", "\n    "))
