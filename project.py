"""The owner's own project: copy it without secrets, start it in a sealed container and run tests on it. No AI.

    python project.py PROJECT_FOLDER

This command only shows what would be copied and what would stay out. It changes nothing.
"""
import ast
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import referee
from referee import DockerProblem, Result

HERE = Path(__file__).resolve().parent
FILES = HERE / "project_files"
PYTHON = "python:3.13-slim"
TIME_LIMIT = 90
MOST_FILES, MOST_BYTES, LARGEST_FILE = 3000, 40_000_000, 2_000_000
MOST_OWN_TESTS = 60
LOW_DISK_GB = 5
MADE_UP = "made-up-value-for-tests-0123456789abcdef"

SKIP_FOLDERS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", ".nox", ".idea", ".vscode", ".claude", ".cursor", ".ssh", ".aws", "site-packages", ".eggs",
}  # fmt: skip
MAC_FOLDERS = {"Desktop", "Documents", "Downloads", "Library", "Movies", "Music", "Pictures", "Public", "Applications"}
SKIP_FILES = {"CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".mcp.json", ".DS_Store"}  # instructions for other agents
EXAMPLES = (".env.example", ".env.sample", ".env.template", "env.example", ".env.dist")
SECRET_NAMES = re.compile(
    r"^\.env($|\.)|\.env$|^\.(netrc|pgpass|npmrc|pypirc)$|\.(pem|key|p12|pfx|jks|keystore|kdbx|ovpn|crt)$|^id_(rsa|dsa|ecdsa|ed25519)"
    r"|^(credentials?|tokens?|secrets?|client_secrets?|service[-_]?account)([-_.].*)?\.(json|ya?ml|toml|txt|ini|pickle|pkl)$", re.I)  # fmt: skip
DATA = re.compile(r"\.(db|sqlite3?|db-(wal|shm|journal)|sqlite3?-(wal|shm|journal)|dump|bak|log|pyc)$", re.I)
SECRET_TEXT = re.compile(
    r"sk-ant-[\w-]{20}|sk-(proj-)?[A-Za-z0-9_-]{32}|gh[pousr]_[A-Za-z0-9]{30}|github_pat_\w{30}|AKIA[0-9A-Z]{16}|AIza[\w-]{35}"
    r"|xox[abpr]-[\w-]{20}|GOCSPX-[\w-]{20}|gsk_[A-Za-z0-9]{40}|[sr]k_live_[A-Za-z0-9]{20}|-----BEGIN [A-Z ]*PRIVATE KEY-----")  # fmt: skip


class NotPossible(Exception):
    """This project cannot be attacked as it is. The message is for its owner."""


# ---------- Copying ----------


def look_through(source):
    """The files to copy and the ones that stay out, with the reason. Only reads."""
    take, leave, size = [], [], 0
    for folder, folders, names in os.walk(source):
        here = Path(folder)
        folders[:] = sorted(d for d in folders if d not in SKIP_FOLDERS and not (here / d).is_symlink()
                            and not (here / d / "pyvenv.cfg").exists())  # fmt: skip
        for name in sorted(names):
            file = here / name
            shown = str(file.relative_to(source))
            if name in SKIP_FILES or file.is_symlink() or not file.is_file():
                continue
            if SECRET_NAMES.search(name) and name not in EXAMPLES:
                leave.append([shown, "may hold secrets"])
            elif DATA.search(name):
                leave.append([shown, "saved data"])
            elif file.stat().st_size > LARGEST_FILE:
                leave.append([shown, "very large"])
            elif SECRET_TEXT.search(file.read_text(errors="replace")):
                leave.append([shown, "contains something that looks like a real key"])
            else:
                take.append(shown)
                size += file.stat().st_size
            if len(take) > MOST_FILES or size > MOST_BYTES:
                raise NotPossible(f"This folder is too large (more than {MOST_FILES} files or {MOST_BYTES // 10**6} MB of code). "
                                  "Choose the folder of the FastAPI part only.")  # fmt: skip
    return take, leave


def check_source(text):
    """The folder that the owner named, if it is one that we may read."""
    source = Path(text.strip()).expanduser()
    if not text.strip() or not source.is_absolute() or not source.is_dir():
        raise NotPossible("There is no such folder. Give its full path.")
    source = source.resolve()
    if source in (Path("/"), Path.home(), *Path.home().parents) or source.parent == Path.home() and source.name in MAC_FOLDERS:
        raise NotPossible("This folder holds much more than one project. Choose the project's own folder.")
    if source == HERE or HERE in source.parents or source in HERE.parents:
        raise NotPossible("This folder belongs to Hacker vs Builder itself, or contains it.")
    if not any("fastapi" in f.read_text(errors="replace").lower() for f in python_files(source)):
        raise NotPossible("No FastAPI code was found in this folder. Other kinds of projects are not possible yet.")
    return source


def uses_fastapi(folder):
    """2 if this folder looks like a FastAPI project, 1 if a folder in it does, else 0. A quick look, not a check."""

    def named(place):
        try:
            files = [f for f in place.iterdir() if f.suffix == ".py" or f.name in ("pyproject.toml", "Pipfile") or f.name.startswith("requirements")]
            return any("fastapi" in f.read_text(errors="replace").lower() for f in files[:30] if f.is_file() and f.stat().st_size < 200_000)
        except OSError:
            return False

    return 2 if named(folder) else 1 if any(named(sub) for sub in subfolders(folder)[:40]) else 0


def subfolders(folder):
    try:
        found = [f for f in folder.iterdir() if not f.name.startswith(".") and f.name not in SKIP_FOLDERS and f.is_dir() and not f.is_symlink()]
    except OSError:
        return []
    return sorted((f for f in found if not (f / "pyvenv.cfg").exists()), key=lambda f: f.name.lower())


def look_around(text=""):
    """What the page's folder picker shows: the folders in one folder of the owner's home, by name only."""
    home, folder = Path.home().resolve(), Path(text or HERE.parent).expanduser().resolve()
    if not folder.is_dir() or home != folder and home not in folder.parents:
        folder = home
    inside = [f for f in subfolders(folder) if f != HERE and not (folder == home and f.name == "Library")][:200]
    look = folder != home  # the home folder itself is only listed, because looking into each part of it is slow and asks for permissions
    return {"path": str(folder), "up": None if folder == home else str(folder.parent), "project": uses_fastapi(folder) if look and folder not in HERE.parents else 0,
            "folders": [{"name": f.name, "path": str(f), "project": uses_fastapi(f) if look else 0} for f in inside]}  # fmt: skip


def python_files(folder):
    for here, folders, names in os.walk(folder):
        folders[:] = sorted(d for d in folders if d not in SKIP_FOLDERS and not (Path(here) / d / "pyvenv.cfg").exists())
        yield from (Path(here) / n for n in sorted(names) if n.endswith(".py") and not (Path(here) / n).is_symlink())


def bring_in(source, target):
    """Copy the project. The original is only read."""
    take, leave = look_through(source)
    for name in take:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target / name)
    return leave


def copy_project(source, target):
    shutil.copytree(source, target, ignore=lambda folder, names: [
        n for n in names if n in SKIP_FOLDERS or DATA.search(n) or (Path(folder) / n).is_symlink()])  # fmt: skip


# ---------- Finding out how it starts ----------


def is_test(path):
    return path.name.startswith("test_") or path.name.endswith("_test.py") or path.name == "conftest.py" or "tests" in path.parts


def calls(node, name):
    return isinstance(node, ast.Call) and name in (getattr(node.func, "id", None), getattr(node.func, "attr", None))


def find_starts(app):
    """Places where the project seems to make its FastAPI app, the most likely first: (root folder, "module:name")."""
    found, factories, trees = [], set(), {}
    for file in python_files(app):
        path = file.relative_to(app)
        if not is_test(path):
            try:
                trees[path] = ast.parse(file.read_text(errors="replace"))
            except (SyntaxError, ValueError):
                continue
    for path, tree in trees.items():
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and any(calls(inner, "FastAPI") for inner in ast.walk(node)):
                factories.add(node.name)
                free = len(node.args.args) + len(node.args.posonlyargs) - len(node.args.defaults)
                if not free and all(node.args.kw_defaults):
                    found.append((path, node.name + "()"))
    for path, tree in trees.items():
        for node in tree.body:
            value = getattr(node, "value", None)
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and any(calls(value, name) for name in ("FastAPI", *factories)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if isinstance(target, ast.Name):
                    found.insert(0, (path, target.id))
    usual = {"main": 0, "app": 1, "server": 2, "api": 3}
    found.sort(key=lambda f: (f[1].endswith("()"), usual.get(f[0].stem, 4), len(f[0].parts)))
    return [(root, f"{module}:{name}") for path, name in found for root, module in modules(app, path)]


def modules(app, path):
    """The ways to import a file: from the folder above its package, from the project's folder, from its own folder."""
    parts = path.with_suffix("").parts
    top = len(parts) - 1
    while top and (app.joinpath(*parts[:top]) / "__init__.py").exists():
        top -= 1
    for cut in dict.fromkeys((top, 0, len(parts) - 1)):
        if all(part.isidentifier() for part in parts[cut:]):
            yield "/".join(parts[:cut]) or ".", ".".join(parts[cut:])


def read_requirements(app, root):
    """What to install. Reads files that name other files, and leaves out the project itself."""
    lines, seen = [], set()

    def read(file):
        if file in seen or not file.is_file() or app not in file.parents:
            return
        seen.add(file)
        for line in file.read_text(errors="replace").splitlines():
            line = re.sub(r"(^|\s)#.*$", "", line).strip()
            other = re.match(r"(?:-r|--requirement)[ =]?\s*(.+)", line)
            if other:
                read((file.parent / other[1]).resolve())
            elif line and not line.startswith(("-", ".", "/", "file:")) and "file:" not in line:
                lines.append(line.rstrip("\\").strip())

    for folder in dict.fromkeys((app / root, app)):
        for name in ("requirements.txt", "requirements-dev.txt", "requirements-test.txt", "dev-requirements.txt"):
            read((folder / name).resolve())
        toml = folder / "pyproject.toml"
        if not lines and toml.is_file():
            try:
                data = tomllib.loads(toml.read_text(errors="replace"))
            except tomllib.TOMLDecodeError:
                continue
            lines += [str(d) for d in data.get("project", {}).get("dependencies", [])]
            for group in data.get("project", {}).get("optional-dependencies", {}).values():
                lines += [str(d) for d in group]
            poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
            lines += [n + (f"=={v}" if re.match(r"\d", str(v)) else "") for n, v in poetry.items() if n != "python"]
        if lines:
            break
    return sorted({line for line in lines if not line.startswith("--hash")}) or ["fastapi", "uvicorn", "python-multipart"]


def read_env(app, root, owner):
    """Settings for the sealed app: the owner's own test values, then the project's example file, then made-up ones."""
    env, text = {}, {f: f.read_text(errors="replace") for f in python_files(app) if not is_test(f.relative_to(app))}
    for code in text.values():
        for name in re.findall(r"""(?:environ\[|environ\.get\(|getenv\()\s*["'](\w+)["']\s*[\])]""", code):
            env[name] = MADE_UP
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):  # pydantic settings without a default
            if isinstance(node, ast.ClassDef) and any("Settings" in ast.unparse(base) for base in node.bases):
                for field in node.body:
                    if isinstance(field, ast.AnnAssign) and field.value is None and isinstance(field.target, ast.Name):
                        kind = ast.unparse(field.annotation)
                        env[field.target.id.upper()] = "1" if re.search(r"int|float|bool", kind) else MADE_UP
    for folder in dict.fromkeys((app, app / root)):
        for name in EXAMPLES:
            for line in (folder / name).read_text(errors="replace").splitlines() if (folder / name).is_file() else []:
                match = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
                if match:
                    value = re.sub(r"\s+#.*$", "", match[2]).strip("\"'")
                    env[match[1]] = value or env.get(match[1], MADE_UP)
    slow = any("create_async_engine" in code for code in text.values())
    for name, value in env.items():
        if re.search(r"DATABASE|DB_UR[LI]|SQLALCHEMY", name) and (value == MADE_UP or re.match(r"(postgres|mysql|mariadb)", value)):
            env[name] = "sqlite" + ("+aiosqlite" if slow else "") + ":////tmp/attack.db"
        elif value == MADE_UP and name.endswith("PORT"):
            env[name] = "8000"
        elif value == MADE_UP and name.endswith(("URL", "URI", "HOST")):
            env[name] = "http://localhost:9"
    return {**env, **owner}


# ---------- Running it ----------


def image_for(requirements):
    """An image with the project's packages. Installing them is the only step that uses the internet."""
    referee.check_docker()
    recipe = f"FROM {PYTHON}\nCOPY requirements.txt /r.txt\nRUN pip install --no-cache-dir --disable-pip-version-check -r /r.txt pytest httpx" + (
        " aiosqlite" if any(re.match("sqlalchemy", r, re.I) for r in requirements) else "") + "\nENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\n"  # fmt: skip
    text = "\n".join(requirements) + "\n"
    image = "hvb-project:" + hashlib.sha256((recipe + text).encode()).hexdigest()[:12]
    if referee.docker("image", "inspect", image).returncode == 0:
        return image
    free = shutil.disk_usage(HERE).free / 1e9
    if free < LOW_DISK_GB:
        raise NotPossible(f"Only {free:.0f} GB of disk are free, and the project's packages need room. Free at least {LOW_DISK_GB} GB first.")
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "Dockerfile").write_text(recipe)
        (Path(folder) / "requirements.txt").write_text(text)
        built = referee.docker("build", "-q", "-t", image, folder, timeout=1200)
    if built.returncode != 0:
        errors = [line for line in built.stderr.splitlines() if "ERROR" in line or "error:" in line]
        raise NotPossible("The project's packages could not be installed:\n" + "\n".join(errors[-8:] or [built.stderr[-1200:]]))
    return image


def run_sealed(app, plan, files, command, time_limit=TIME_LIMIT):
    """Run a command next to a copy of the project, without internet. Returns the exit code, the output and the files it made."""
    name = referee.CONTAINER_PREFIX + "project-" + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="hvb-project-") as folder:
        work, out = Path(folder).resolve() / "work", Path(folder).resolve() / "out"
        work.mkdir()
        out.mkdir()
        copy_project(app, work / "project")
        shutil.copy(FILES / "hvb_start.py", work)
        (work / "plan.json").write_text(json.dumps({key: plan[key] for key in ("root", "start", "env")}))
        for target, content in files.items():
            (work / target).parent.mkdir(parents=True, exist_ok=True)
            (work / target).write_text(content)
        try:
            run = subprocess.run(
                ["docker", "run", "--rm", "--init", "--name", name, "--network", "none",
                 "--memory", "1g", "--memory-swap", "1g", "--cpus", "1", "--pids-limit", "128",
                 "--read-only", "--tmpfs", "/tmp:size=512m", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                 "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp", "--env", "PYTHONPATH=/work", "--workdir", "/work",
                 "--volume", f"{work}:/work:ro", "--volume", f"{out}:/out", plan["image"],
                 "timeout", "--kill-after=2", str(time_limit), "python", *command],
                capture_output=True, text=True, errors="replace", timeout=time_limit + 30,
            )  # fmt: skip
            code, output = run.returncode, run.stdout + run.stderr
        except subprocess.TimeoutExpired:
            code, output = 124, ""
        finally:
            referee.docker("rm", "--force", name)
        if code == 125:
            raise DockerProblem("Docker could not start the test container:\n" + output[-2000:])
        return code, output, {p.name: p.read_text(errors="replace") for p in out.iterdir() if p.is_file() and not p.is_symlink()}


def make_plan(app, owner_env, start=""):
    """Find a way to start the project that really works."""
    starts = find_starts(app)
    if start:
        module, _, name = start.partition(":")
        if not re.fullmatch(r"[\w.]+:\w+(\(\))?", start):
            raise NotPossible('Write the start like this: "folder.file:app", or "folder.file:create_app()".')
        path = Path(*module.split(".")).with_suffix(".py")
        roots = [str(f.parent.relative_to(app).joinpath(*[".."] * module.count("."))) for f in python_files(app) if f.relative_to(app).parts[-len(path.parts):] == path.parts]
        starts = [(os.path.normpath(root), f"{module}:{name}") for root in roots]
    if not starts:
        raise NotPossible("No place was found that makes the FastAPI app without needing arguments. "
                          'Tell where it starts, for example "main:app". If only a function with arguments makes it, '
                          "add a small file that calls it, for example app = create_app(...).")  # fmt: skip
    problems = []
    for root, place in starts[:6]:
        plan = {"root": root, "start": place, "env": read_env(app, root, owner_env)}
        plan["image"] = image_for(read_requirements(app, root))
        code, output, made = run_sealed(app, plan, {}, ["hvb_start.py"])
        if "start.json" in made:
            return {**plan, "routes": json.loads(made["start.json"])["routes"]}
        lines = [line for line in output.strip().splitlines() if line.strip()]
        problems.append(f"{place}: " + ("it did not start in time" if code in (124, 137) else " ".join(lines[-2:])[-400:] or "it stopped"))
    raise NotPossible("The project does not start in the sealed container. It has no internet, no secrets and no other services there.\n"
                      + "\n".join(problems))  # fmt: skip


def recorder():
    return "def _record(" + (referee.FILES / "conftest.py").read_text().split("def _record(", 1)[1]


def outcomes_of(app, plan, files, command):
    code, output, made = run_sealed(app, plan, files, command)
    if code in (124, 137):
        return None, f"Stopped: over the {TIME_LIMIT} second time limit or out of memory."
    try:
        return json.loads(made["result.json"]), ""
    except (KeyError, ValueError):
        referee.check_docker()  # Docker going away must not look like a broken test.
        return None, "The test run crashed.\n" + output[-3000:]


def bug_files(test, more=""):
    return {"conftest.py": (FILES / "fixtures.py").read_text() + recorder() + more,
            "pytest.ini": (referee.FILES / "pytest.ini").read_text(), "tests/test_file.py": Path(test).read_text(errors="replace")}  # fmt: skip


BUG_COMMAND = ["-m", "pytest", "-c", "/work/pytest.ini", "tests/test_file.py"]


def judge_bug(app, plan, test):
    """Run one bug test and return pass, fail or invalid."""
    outcomes, problem = outcomes_of(app, plan, bug_files(test), BUG_COMMAND)
    return Result(Path(test).name, *(referee.combine(outcomes) if outcomes is not None else ("invalid", problem)))


OWN = (
    "import sys, hvb_start; hvb_start.prepare(); import os; os.chdir('/tmp/project'); sys.path.insert(0, '/tmp/project'); "
    "import pytest; sys.exit(pytest.main(['-q', '-o', 'addopts=', '-p', 'no:cacheprovider', '-p', 'hvb_recorder', sys.argv[1]]))"
)


def run_own(app, plan, name):
    """Run one of the project's own test files, with the project's own settings. Returns {test: result}."""
    plugin = "import json\nfrom pathlib import Path\n\nimport pytest\n\nRESULT_FILE = Path('/out/result.json')\n_outcomes = []\n\n\n" + recorder()
    outcomes, problem = outcomes_of(app, plan, {"hvb_recorder.py": plugin}, ["-c", OWN, name])
    return {o["test"]: o for o in outcomes or []}, problem


def many(work, items):
    with ThreadPoolExecutor(referee.WORKERS) as pool:
        return list(pool.map(work, items))


# ---------- The changes ----------


def protected(app):
    """Files that a repair may not change: tests, and what is installed."""
    return [f.relative_to(app) for f in sorted(app.rglob("*")) if f.is_file() and (
        is_test(f.relative_to(app)) or f.name in ("pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml") or re.match(r".*requirements.*\.txt$", f.name))]  # fmt: skip


def changes(original, app):
    """What the repairs changed: a list of files with their differences."""
    names = {str(f.relative_to(base)) for base in (original, app) for f in base.rglob("*") if f.is_file() and "__pycache__" not in f.parts}
    found = []
    for name in sorted(names):
        old, new = ((base / name).read_text(errors="replace") if (base / name).is_file() else None for base in (original, app))
        if old != new:
            diff = difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(), f"a/{name}", f"b/{name}", lineterm="")
            found.append({"file": name, "kind": "new" if old is None else "gone" if new is None else "changed", "diff": "\n".join(diff)})
    return found


def apply_changes(source, original, app, backup):
    """Put the repairs into the owner's folder, after the owner said so. All files or none."""
    source, found = Path(source), [c for c in changes(original, app) if c["kind"] != "gone"]
    if not found:
        raise NotPossible("There is nothing to put in: the repairs changed no file.")
    for change in found:
        target = source / change["file"]
        if target.is_symlink() or source.resolve() not in target.resolve().parents:
            raise NotPossible(f"{change['file']} is a link or lies outside your project, so nothing was changed.")
        now = target.read_bytes() if target.is_file() else None
        before = (original / change["file"]).read_bytes() if change["kind"] == "changed" else None
        if now == (app / change["file"]).read_bytes():
            continue  # it is in already
        if now != before:
            raise NotPossible(f"{change['file']} is different from the copy that was checked, so nothing was changed. Attack the project again first.")
    done = []
    for change in found:
        target = source / change["file"]
        if target.is_file():
            (backup / change["file"]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / change["file"])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((app / change["file"]).read_bytes())
        done.append(change["file"])
    return done


def contract(plan, name, own_tests, left_out):
    """CONTRACT.md for the agents: how this project is started and tested."""
    lines = "\n".join(f"- {route}" for route in plan["routes"][:200]) or "- none found"
    return f"""# How to test this project

`app/` holds a copy of an existing project, "{name}". Its owner wrote it and asked for this check. It was not built from a contract, so this file only describes how its tests run.

## The project

- It is a Python FastAPI project. It starts with `{plan['start']}`, imported from the folder `app/{'' if plan['root'] == '.' else plan['root'] + '/'}`.
- What it should do follows from its README, its code and its own tests.
- Its addresses:
{lines}

## The tests

- Every test file works by itself. Do not write a `conftest.py`. The referee supplies these fixtures:
  - `client`: a FastAPI `TestClient` for the project, started on a fresh copy without saved data. If the project crashes, the response has status 500; the exception does not reach the test.
  - `app`: the same FastAPI app, for tests that need `app.dependency_overrides` or `app.state`.
  - `project_dir`: the folder from which the project runs, on a copy that a test may change.
- After asking for one of these fixtures, a test can import the project's modules in the same way as the project does. Sign up users and prepare data through the project's own addresses or modules.
- The referee runs each file in Docker, with no internet and a time limit. It gives one result:
  - `pass`: the behaviour is correct.
  - `fail`: the test ran and an `assert` failed. This proves a bug.
  - `invalid`: the test crashed, was skipped, could not start, timed out or contains no test. This proves nothing.
- So a bug test must `assert` the correct behaviour, and fail while the bug exists.
- Installed are Python 3.13, pytest, httpx and the packages from the project's own requirements.

## What is not a bug

- These settings have made-up or example values here: {', '.join(sorted(plan['env'])) or 'none'}. If a value names a database, SQLite takes the place of the real one.
- Outside services cannot be reached. That a call to one fails is not a bug. That the project then leaks, loses or wrongly reports something can be one. A test may replace such a call with a stand-in.
- These files were left out of the copy, so their absence is not a bug: {', '.join(f for f, _ in left_out[:30]) or 'none'}.

## Repairs

- Change only what the bug needs, in the style of the project. Do not reformat anything.
- The project's own tests ({len(own_tests)} files that pass now) must still pass. Changes to tests, requirements and `pyproject.toml` are thrown away.
"""


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        chosen = check_source(sys.argv[1])
        taken, left = look_through(chosen)
    except NotPossible as no:
        sys.exit(str(no))
    print(f"{len(taken)} files would be copied:", *taken, sep="\n  ")
    print(f"\n{len(left)} files stay out:", *(f"{file} ({why})" for file, why in left), sep="\n  ")
