"""Attacking the owner's own project: is it copied without secrets, started, tested, and never changed unasked? Stand-in agents."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import project
import run
from test_studio import page  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
FAKE_KEY = "sk-ant-" + "a1B2" * 8
PRIVATE_LOAN = '''"""A member can read the loan of another member.

Members are harmed.
"""
def test_x(client):
    def login(email):
        body = {"email": email, "password": "a-long-password"}
        client.post("/register", json=body)
        return {"Authorization": "Bearer " + client.post("/login", json=body).json()["token"]}
    staff, reader, other = login("staff@example.com"), login("a@example.com"), login("b@example.com")
    book = client.post("/books", json={"title": "Dune", "copies": 1}, headers=staff).json()
    loan = client.post("/loans", json={"book_id": book["id"]}, headers=reader).json()
    assert client.get(f"/loans/{loan['id']}", headers=other).status_code in (403, 404), "the loan was shown"
'''
LOANS = (ROOT / "tests/own_project/backend/library/routers/loans.py").read_text()
LEAK = "    loan = session.get(Loan, loan_id)\n    if loan is None:\n"
REPAIRED = LOANS.replace(LEAK, "    loan = session.get(Loan, loan_id)\n    if loan is None or not (member.staff or loan.member_id == member.id):\n")
assert REPAIRED != LOANS


@pytest.fixture
def mine(tmp_path):
    """The owner's folder, with things in it that must stay there."""
    folder = tmp_path / "My Library"
    shutil.copytree(ROOT / "tests/own_project", folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name, text in ((".env", "TOKEN_SECRET=mine"), ("backend/credentials.json", "{}"), ("backend/token.json", "{}"), ("backend/server.key", "x"),
                       ("backend/library.db", "x"), ("backend/notes.py", f"KEY = '{FAKE_KEY}'"), (".git/config", "x"), ("CLAUDE.md", "x"),
                       (".claude/settings.json", "{}"), ("env2/pyvenv.cfg", "x"), ("env2/lib.py", "x")):  # fmt: skip
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    (folder / "backend/link.py").symlink_to("/etc/hosts")
    return folder


def everything(folder):
    return {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


def attack(tmp_path, mine, *more, fixes=None, code=0):
    fake, sites = tmp_path / "fake", tmp_path / "sites"
    for agent, files in {"hunter": {"new_tests/test_1.py": PRIVATE_LOAN}, "fixer": fixes or {"app/backend/library/routers/loans.py": REPAIRED},
                         "judge": {"verdicts.json": json.dumps([{"id": "r1_hunter_1", "verdict": "real", "reason": "because"}])}}.items():  # fmt: skip
        for name, text in files.items():
            target = fake / agent / "any" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
    env = {**os.environ, "CLAUDE_BIN": str(ROOT / "tests/fake_claude.py"), "FAKE_DIR": str(fake), "HVB_SITES": str(sites)}
    done = subprocess.run([sys.executable, ROOT / "run.py", "--project", str(mine), "--mine", "--rounds", "1", *more],
                          env=env, capture_output=True, text=True, timeout=300)  # fmt: skip
    assert done.returncode == code, done.stdout + done.stderr
    site = next(sites.iterdir())
    return site, json.loads((site / "results.json").read_text()), done.stdout


def test_secrets_and_saved_data_never_reach_the_copy(tmp_path, mine):
    left = dict(project.bring_in(mine, tmp_path / "copy"))
    assert set(left) == {".env", "backend/credentials.json", "backend/token.json", "backend/server.key", "backend/library.db", "backend/notes.py"}
    copied = everything(tmp_path / "copy")
    assert set(copied) == {n for n in everything(ROOT / "tests/own_project") if "__pycache__" not in n}
    assert FAKE_KEY.encode() not in b"".join(copied.values())


def test_a_bug_is_proven_and_fixed_on_the_copy_only(tmp_path, mine):
    before = everything(mine)
    site, state, output = attack(tmp_path, mine, "--about", "Loans are private")
    assert everything(mine) == before
    assert [f["status"] for f in state["findings"]] == ["fixed"], output
    plan = state["project"]["plan"]
    assert (plan["root"], plan["start"], len(plan["routes"])) == ("backend", "library.main:app", 10)
    assert plan["env"]["DATABASE_URL"].startswith("sqlite") and "mine" not in plan["env"].values()
    assert state["project"]["own_results"] == {"pass": 4, "fail": 0, "invalid": 1}
    asked = (tmp_path / "fake/hunter/prompt_1.txt").read_text()
    assert "Loans are private" in asked and "A small API for a town library" in asked
    seen = (tmp_path / "fake/hunter/files_1.txt").read_text()
    assert "app/backend/library/main.py" in seen and "credentials" not in seen and ".env\n" not in seen
    assert [c["file"] for c in project.changes(site / "original", site / "app")] == ["backend/library/routers/loans.py"]
    # The attack can be watched, like one on a site.
    import replay
    story = replay.replay(site, state["findings"][0])
    assert [step["attack"] for step in story["steps"]] == [False] * (len(story["steps"]) - 1) + [True], "only the look at the other loan is the hack"
    assert story["worked"] == "the loan was shown" and story["steps"][-1]["new"]["status"] == 404


def test_a_repair_that_breaks_the_projects_own_tests_is_thrown_away(tmp_path, mine):
    weak = "def test_borrow_and_bring_back():\n    pass\n\n\ndef test_extend():\n    pass\n"
    broken = REPAIRED.replace("loan.extended += 1", "pass")
    site, state, output = attack(tmp_path, mine, fixes={"app/backend/library/routers/loans.py": broken, "app/backend/tests/test_loans.py": weak})
    assert state["findings"][0]["status"] == "open" and "it broke backend/tests/test_loans.py" in output
    assert project.changes(site / "original", site / "app") == []


def test_changed_tests_and_requirements_never_stay(tmp_path, mine):
    fixes = {"app/backend/library/routers/loans.py": REPAIRED, "app/backend/tests/test_new.py": "x", "app/backend/requirements.txt": "evil-package\n"}
    site, state, _ = attack(tmp_path, mine, fixes=fixes)
    assert [c["file"] for c in project.changes(site / "original", site / "app")] == ["backend/library/routers/loans.py"]


@pytest.fixture
def repaired(tmp_path):
    for name in ("mine", "original", "app"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "main.py").write_text("old\n")
    (tmp_path / "app/main.py").write_text("new\n")
    (tmp_path / "app/extra.py").write_text("more\n")
    return [tmp_path / name for name in ("mine", "original", "app", "backup")]


def test_repairs_go_in_with_a_copy_of_the_old_files(repaired):
    mine, _, _, backup = repaired
    assert project.apply_changes(*repaired) == ["extra.py", "main.py"]
    assert everything(mine) == {"main.py": b"new\n", "extra.py": b"more\n"} and everything(backup) == {"main.py": b"old\n"}


@pytest.mark.parametrize("trouble", ["changed", "taken", "link"])
def test_repairs_never_overwrite_newer_work(repaired, tmp_path, trouble):
    mine, _, _, backup = repaired
    if trouble == "changed":
        (mine / "main.py").write_text("newer\n")
    elif trouble == "taken":
        (mine / "extra.py").write_text("my own\n")
    else:
        (tmp_path / "outside.py").write_text("old\n")
        (mine / "main.py").unlink()
        (mine / "main.py").symlink_to(tmp_path / "outside.py")
    before = everything(mine)
    with pytest.raises(project.NotPossible, match="nothing was changed"):
        project.apply_changes(*repaired)
    assert everything(mine) == before and not backup.exists()


def test_only_the_folder_of_one_fastapi_project_is_taken(tmp_path):
    (tmp_path / "other").mkdir()
    (tmp_path / "other/main.py").write_text("print('no web')")
    for bad in ("", "relative/path", "/", str(Path.home()), str(Path.home() / "Downloads"), str(ROOT), str(ROOT.parent), str(ROOT / "tests"),
                str(tmp_path / "missing"), str(tmp_path / "other")):  # fmt: skip
        with pytest.raises(project.NotPossible):
            project.check_source(bad)


@pytest.mark.parametrize("files, start", [
    ({"main.py": "from fastapi import FastAPI\napp = FastAPI()"}, (".", "main:app")),
    ({"src/shop/__init__.py": "", "src/shop/web.py": "import fastapi\nserver: object = fastapi.FastAPI()"}, ("src", "shop.web:server")),
    ({"api.py": "def create_app(debug=False):\n    return FastAPI()"}, (".", "api:create_app()")),
    ({"api.py": "def create_app(x):\n    return FastAPI()", "run.py": "from api import create_app\nweb = create_app(1)"}, (".", "run:web")),
    ({"tests/test_a.py": "app = FastAPI()", "api.py": "def create_app(x):\n    return FastAPI()"}, None),
])  # fmt: skip
def test_the_start_is_found(tmp_path, files, start):
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    assert (project.find_starts(tmp_path) or [None])[0] == start


def test_a_project_that_does_not_start_says_why(tmp_path):
    folder = tmp_path / "broken"
    folder.mkdir()
    (folder / "main.py").write_text("from fastapi import FastAPI\nimport not_installed_here\napp = FastAPI()")
    (folder / "requirements.txt").write_text("fastapi>=0.115,<1\nuvicorn\n")
    _, state, output = attack(tmp_path, folder, code=1)
    assert state["status"] == "stopped" and "No module named 'not_installed_here'" in state["message"]


def test_nothing_starts_without_the_owners_word():
    done = subprocess.run([sys.executable, ROOT / "run.py", "--project", "/tmp/x"], capture_output=True, text=True)
    assert done.returncode == 2 and "--mine" in done.stderr


def test_the_page_asks_first_and_changes_nothing_by_itself(page, mine, tmp_path):  # noqa: F811
    assert page.post("/api/start", json={"project": str(mine)}).status_code == 422
    assert page.post("/api/start", json={"project": str(Path.home()), "mine": True}).status_code == 422
    folder = page.sites / "own"
    project.bring_in(mine, folder / "original")
    shutil.copytree(folder / "original", folder / "app")
    (folder / "app/backend/library/routers/loans.py").write_text(REPAIRED)
    plan = {"root": "backend", "start": "library.main:app", "env": {"TOKEN_SECRET": "typed-by-owner"}, "routes": []}
    state = {**run.fresh_state("Your project x"), "status": "finished", "built": True,
             "project": {"name": "x", "source": str(mine), "about": "", "start": "", "left_out": [[".env", "may hold secrets"]], "plan": plan}}  # fmt: skip
    (folder / "results.json").write_text(json.dumps(state))
    before, answer = everything(mine), page.get("/api/run/own")
    shown = answer.json()["project"]
    assert "typed-by-owner" not in answer.text and [c["file"] for c in shown["changes"]] == ["backend/library/routers/loans.py"]
    assert page.post("/api/start", json={"site": "own", "change": "More"}).status_code == 409
    assert page.post("/api/open", json={"site": "own"}).status_code == 409
    assert everything(mine) == before
    assert page.post("/api/apply", json={"site": "own"}).json() == {"files": ["backend/library/routers/loans.py"]}
    assert (mine / "backend/library/routers/loans.py").read_text() == REPAIRED
    kept = Path(page.get("/api/run/own").json()["project"]["applied"]["backup"])
    assert (kept / "backend/library/routers/loans.py").read_text() == LOANS


def test_the_folder_picker_shows_only_names_in_the_home_folder(page, tmp_path, monkeypatch):  # noqa: F811
    home = tmp_path / "home"
    for name, text in (("work/api/main.py", "from fastapi import FastAPI"), ("work/group/api/requirements.txt", "fastapi"), ("work/photos/a.txt", "x"),
                       ("work/.hidden/main.py", "fastapi"), ("work/venv/x.py", "fastapi")):  # fmt: skip
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(text)
    (home / "work/link").symlink_to("/etc")
    monkeypatch.setattr(Path, "home", lambda: home)
    seen = page.post("/api/folders", json={"path": str(home / "work")}).json()
    assert [(f["name"], f["project"]) for f in seen["folders"]] == [("api", 2), ("group", 1), ("photos", 0)] and seen["up"] == str(home.resolve())
    for outside in ("/etc", "/", str(tmp_path), str(home / "missing"), str(home / "work/link")):
        assert page.post("/api/folders", json={"path": outside}).json()["path"] == str(home.resolve())
    assert page.post("/api/folders", json={}, headers={"x-studio": ""}).status_code == 403


def test_the_folder_picker_does_not_offer_a_folder_that_would_be_refused():
    first = project.look_around()
    assert first["project"] == 0 and str(ROOT) not in [f["path"] for f in first["folders"]]


def test_a_project_directly_in_the_home_folder_is_fine(tmp_path, monkeypatch):
    for name in ("my-api", "Documents"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "main.py").write_text("from fastapi import FastAPI")
    monkeypatch.setattr(Path, "home", lambda: tmp_path.resolve())
    assert project.check_source(str(tmp_path / "my-api")).name == "my-api"
    with pytest.raises(project.NotPossible):
        project.check_source(str(tmp_path / "Documents"))
