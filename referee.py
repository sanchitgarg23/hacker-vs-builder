"""The referee: plain code, no AI. Runs one test file at a time in a sealed Docker container.

Command line: python referee.py SITE_FOLDER TEST_FILE [TEST_FILE ...]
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
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = HERE / "referee_files"
TIME_LIMIT = 60
WORKERS = 3
CONTAINER_PREFIX = "hvb-"


class DockerProblem(Exception):
    """Docker itself did not work. This says nothing about the site or the test."""


@dataclass
class Result:
    file: str
    result: str  # pass, fail or invalid
    detail: str = ""


def docker(*args, timeout=30):
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise DockerProblem("Docker is not installed. Install Docker Desktop, start it and try again.")
    except subprocess.TimeoutExpired:
        raise DockerProblem("Docker is not answering. Restart Docker Desktop and try again.")


def check_docker():
    if docker("info", "--format", "{{.ServerVersion}}").returncode != 0:
        raise DockerProblem("Docker is not running. Start Docker Desktop, wait until it is ready and try again.")


def image_name():
    content = (FILES / "Dockerfile").read_bytes() + (HERE / "requirements.txt").read_bytes()
    return "hvb-referee:" + hashlib.sha256(content).hexdigest()[:12]


def prepare():
    """Check Docker and build the test image if it does not exist yet."""
    check_docker()
    image = image_name()
    if docker("image", "inspect", image).returncode == 0:
        return image
    with tempfile.TemporaryDirectory() as folder:
        shutil.copy(FILES / "Dockerfile", folder)
        shutil.copy(HERE / "requirements.txt", folder)
        built = docker("build", "-q", "-t", image, folder, timeout=600)
    if built.returncode != 0:
        raise DockerProblem("Could not build the test image:\n" + built.stderr[-2000:])
    return image


def copy_app(source, target):
    """Copy a site's app folder without links, caches, databases or test settings."""

    def skip(folder, names):
        return [
            name
            for name in names
            if name in ("__pycache__", "conftest.py")
            or name.endswith((".pyc", ".db"))
            or (Path(folder) / name).is_symlink()
        ]

    shutil.copytree(source, target, ignore=skip)


def combine(outcomes):
    """One result for a whole file. A file with any broken test proves nothing."""
    if not outcomes:
        return "invalid", "The file contains no test."
    for result in ("invalid", "fail"):
        chosen = [o for o in outcomes if o["outcome"] == result]
        if chosen:
            return result, "\n\n".join(f"{o['test']}\n{o['detail']}" for o in chosen)[-6000:]
    return "pass", f"{len(outcomes)} passed"


def judge(site, test_file, time_limit=TIME_LIMIT):
    """Run one test file against one site and return pass, fail or invalid."""
    image = prepare()
    test_file = Path(test_file)
    name = CONTAINER_PREFIX + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="hvb-referee-") as folder:
        work, out = Path(folder).resolve() / "work", Path(folder).resolve() / "out"
        (work / "tests").mkdir(parents=True)
        out.mkdir()
        copy_app(Path(site) / "app", work / "app")
        shutil.copy(FILES / "conftest.py", work / "conftest.py")
        shutil.copy(FILES / "pytest.ini", work / "pytest.ini")
        shutil.copy(test_file, work / "tests" / "test_file.py")
        command = [
            "docker", "run", "--rm", "--init", "--name", name,
            "--network", "none",
            "--memory", "512m", "--memory-swap", "512m", "--cpus", "1", "--pids-limit", "128",
            "--read-only", "--tmpfs", "/tmp:size=128m",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
            "--volume", f"{work}:/work:ro", "--volume", f"{out}:/out",
            image,
            "timeout", "--kill-after=2", str(time_limit),
            "python", "-m", "pytest", "-c", "/work/pytest.ini", "tests/test_file.py",
        ]  # fmt: skip
        try:
            # The time limit inside the container is the normal one. This one is a safety net.
            run = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=time_limit + 30)
            code, output = run.returncode, run.stdout + run.stderr
        except subprocess.TimeoutExpired:
            code, output = 124, ""
        finally:
            docker("rm", "--force", name)
        if code in (124, 137):
            return Result(test_file.name, "invalid", f"Stopped: over the {time_limit} second time limit or out of memory.")
        if code == 125:
            raise DockerProblem("Docker could not start the test container:\n" + output[-2000:])
        try:
            outcomes = json.loads((out / "result.json").read_text())
        except (OSError, ValueError):
            check_docker()  # Docker going away must not look like a broken test.
            return Result(test_file.name, "invalid", "The test run crashed.\n" + output[-3000:])
        return Result(test_file.name, *combine(outcomes))


def judge_many(site, test_files, time_limit=TIME_LIMIT):
    """Judge each file by itself, a few at a time. Results come back in the same order."""
    if not test_files:
        return []
    prepare()
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(lambda file: judge(site, file, time_limit), test_files))


def feature_tests(site):
    """The site's own feature tests plus the contract test."""
    return [FILES / "test_contract.py", *sorted((Path(site) / "tests").glob("test_*.py"))]


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        results = judge_many(sys.argv[1], sys.argv[2:])
    except DockerProblem as problem:
        sys.exit(str(problem))
    for item in results:
        print(f"{item.result:8} {item.file}")
        if item.result != "pass":
            print("    " + item.detail.replace("\n", "\n    "))
