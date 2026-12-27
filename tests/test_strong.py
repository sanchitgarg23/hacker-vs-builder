"""The stronger hunter: requests at the same moment, the owner's permanent checks, and that nothing old changed. Stand-in agents."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import project
import referee
import replay
import run
from test_studio import page, saved  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
SHOP = '''import sqlite3
import threading

from fastapi import Depends, FastAPI, HTTPException


def create_app(db_path):
    app, lock = FastAPI(), threading.Lock()

    def connect(**more):
        return sqlite3.connect(db_path, check_same_thread=False, **more)

    con = connect()
    con.executescript("CREATE TABLE IF NOT EXISTS stock(n INT); CREATE TABLE IF NOT EXISTS sold(x INT); CREATE TABLE IF NOT EXISTS seen(x INT); INSERT INTO stock VALUES(1);")
    con.close()

    def db():
        con = connect()
        yield con
        con.commit()
        con.close()

    def sell(con):
        if con.execute("SELECT n FROM stock").fetchone()[0] < 1:
            raise HTTPException(409)
        con.execute("UPDATE stock SET n = n - 1")
        con.execute("INSERT INTO sold VALUES(1)")

    @app.post("/looks_first")
    def looks_first(con=Depends(db)):
        sell(con)

    @app.post("/writes_something_else_first")
    def writes_something_else_first(con=Depends(db)):
        con.execute("INSERT INTO seen VALUES(1)")
        con.commit()
        sell(con)

    @app.post("/one_step")
    def one_step(con=Depends(db)):
        if con.execute("UPDATE stock SET n = n - 1 WHERE n > 0").rowcount < 1:
            raise HTTPException(409)
        con.execute("INSERT INTO sold VALUES(1)")

    @app.post("/transaction")
    def transaction():
        con = connect(isolation_level=None)
        con.execute("BEGIN IMMEDIATE")
        try:
            sell(con)
        finally:
            con.execute("COMMIT")
            con.close()

    @app.post("/lock")
    def one_at_a_time():
        with lock:
            con = connect()
            sell(con)
            con.commit()
            con.close()

    return app
'''
LAST_ITEM = '''"""The last item is sold twice when two people buy it at the same moment.

Buyers are harmed.
"""
import sqlite3


def test_x(client, db_path, at_the_same_moment):
    at_the_same_moment(lambda: client.post("/{way}"), lambda: client.post("/{way}"))
    sold = sqlite3.connect(db_path).execute("SELECT count(*) FROM sold").fetchone()[0]
    assert sold == 1, f"{{sold}} sold"
'''


@pytest.fixture
def shop(tmp_path):
    for part in ("app", "bugs"):
        (tmp_path / part).mkdir()
    (tmp_path / "app/__init__.py").touch()
    (tmp_path / "app/main.py").write_text(SHOP)
    return tmp_path


def test_the_last_item_is_sold_twice_only_where_the_code_allows_it(shop):
    expected = {"looks_first": "fail", "writes_something_else_first": "fail", "one_step": "pass", "transaction": "pass", "lock": "pass"}
    for way in expected:
        (shop / f"bugs/test_{way}.py").write_text(run.with_fixture(LAST_ITEM.format(way=way)))
    files = [shop / f"bugs/test_{way}.py" for way in expected]
    results = run.steady(lambda some: referee.judge_many(shop, some), files)
    assert {way: r.result for way, r in zip(expected, results)} == expected, [r.detail[-400:] for r in results]
    assert "2 sold" in results[0].detail


def test_a_race_in_an_owners_project_with_sqlalchemy_is_proven(tmp_path):
    app = tmp_path / "app"
    project.bring_in(ROOT / "tests/own_project", app)
    loans = app / "backend/library/routers/loans.py"
    right = loans.read_text()
    wrong = right.replace("    taken = session.execute(update(Book).where(Book.id == body.book_id, Book.copies > 0).values(copies=Book.copies - 1))\n    if not taken.rowcount:",
                          "    book = session.get(Book, body.book_id)\n    if book is None or book.copies < 1:").replace(  # fmt: skip
                          "    session.add(loan)\n", "    book.copies -= 1\n    session.add(loan)\n")
    assert wrong.count("book.copies -= 1") == 1
    test = tmp_path / "test_race.py"
    test.write_text(run.with_fixture('''"""One copy is lent twice."""
def test_x(client, at_the_same_moment):
    def login(email):
        body = {"email": email, "password": "a-long-password"}
        client.post("/register", json=body)
        return {"Authorization": "Bearer " + client.post("/login", json=body).json()["token"]}
    staff, a, b = login("staff@example.com"), login("a@example.com"), login("b@example.com")
    book = client.post("/books", json={"title": "Dune", "copies": 1}, headers=staff).json()["id"]
    at_the_same_moment(*[lambda h=h: client.post("/loans", json={"book_id": book}, headers=h) for h in (a, b)])
    lent = sum(len(client.get("/loans", headers=h).json()) for h in (a, b))
    assert lent == 1, f"{lent} loans"
'''))
    plan = project.make_plan(app, {}, "")
    assert project.judge_bug(app, plan, test).result == "pass"
    loans.write_text(wrong)
    done = project.judge_bug(app, plan, test)
    assert done.result == "fail" and "2 loans" in done.detail, done.detail


def test_results_that_change_prove_nothing(tmp_path):
    file = tmp_path / "test_a.py"
    file.write_text("at_the_same_moment")
    answers = iter(["fail", "pass", "fail"])
    result = run.steady(lambda some: [referee.Result(f.name, next(answers)) for f in some], [file])
    assert result[0].result == "unreliable"


def test_a_race_can_be_watched(shop, tmp_path):
    test = shop / "bugs/test_r.py"
    test.write_text(run.with_fixture(LAST_ITEM.format(way="looks_first")))
    result, _, steps = replay.record(shop, test)
    assert result == "fail" and [s["kind"] for s in steps] == ["request", "request"], steps
    assert [s["together"] for s in steps] == [0, 1] and replay.tell(steps)[1]["does"].endswith("at the same moment as the one before")


def test_the_old_hunter_did_not_change_and_the_new_one_has_all_of_it():
    old, new = [(ROOT / f".claude/agents/{name}.md").read_text() for name in ("hunter", "hunter-v6")]
    missing = [line for line in old.splitlines()[5:] if line not in new]
    assert missing == ["Your area: everything. It has four parts."] and run.HUNTER == ["hunter"]


GOOD = '''"""Logs in with a wrong password."""
def test_x(client):
    client.post("/api/signup", json={"email": "a@example.com", "password": "Correct-horse-9"})
    assert client.post("/api/login", json={"email": "a@example.com", "password": "Another-horse-9"}).status_code == 401
'''
BAD = '"""x"""\ndef test_x(client):\n    assert client.get("/no-such-page").status_code == 200, "nothing there"\n'


def attack(tmp_path, agent, files, *more):
    """One round on a copy of the demo store that counts as a normal site."""
    sites, fake = tmp_path / "sites", tmp_path / "fake"
    site = sites / "shop"
    if not site.exists():
        referee.copy_app(ROOT / "demo_store/app", site / "app")
        (site / "tests").mkdir()
        (site / "results.json").write_text(json.dumps({**run.fresh_state("A store"), "built": True}))
    for name, text in files.items():
        (fake / name).parent.mkdir(parents=True, exist_ok=True)
        (fake / name).write_text(text)
    (fake / agent).mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "CLAUDE_BIN": str(ROOT / "tests/fake_claude.py"), "FAKE_DIR": str(fake), "HVB_SITES": str(sites)}
    done = subprocess.run([sys.executable, ROOT / "run.py", "--continue", site, "--rounds", "1", *more], env=env, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    return site, json.loads((site / "results.json").read_text()), (fake / agent / "prompt_1.txt").read_text()


def test_every_bug_of_the_owner_gets_a_test(tmp_path):
    (tmp_path / "sites").mkdir()
    run.write_checks(["Wrong password works", "A page is missing", "No boats", "Forgotten"], tmp_path / "sites")
    verdict = json.dumps([{"id": "r1_hunter_v6_" + "check_" + run.hashlib.sha256(b"A page is missing").hexdigest()[:8], "verdict": "real", "reason": "because"}])
    files = {"hunter-v6/any/new_checks/check_1.py": GOOD, "hunter-v6/any/new_checks/check_2.py": BAD, "hunter-v6/any/new_checks/check_3.txt": "It has no boats.",
             "judge/any/verdicts.json": verdict}  # fmt: skip
    site, state, prompt = attack(tmp_path, "hunter-v6", files, "--strong")
    assert [c["status"] for c in state["checks"]] == ["holds", "broken", "not here", "unclear"]
    assert [(f["title"], f["status"]) for f in state["findings"]] == [("A page is missing", "open")]
    assert "3. No boats" in prompt and "SAME_MOMENT.md" in prompt
    assert "SAME_MOMENT.md" in (tmp_path / "fake/hunter-v6/files_1.txt").read_text()
    # The next round asks only for what has no answer yet.
    _, state, _ = attack(tmp_path, "hunter-v6", {"hunter-v6/2/new_checks/check_1.py": GOOD}, "--strong")
    second = (tmp_path / "fake/hunter-v6/prompt_2.txt").read_text()
    assert "1. Forgotten" in second and "new_checks" in second and [c["status"] for c in state["checks"]] == ["holds", "broken", "not here", "holds"]


def test_the_normal_hunter_checks_them_too_but_practice_stores_have_none(tmp_path):
    _, state, prompt = attack(tmp_path, "hunter", {})
    assert [c["text"] for c in state["checks"]] == run.FIRST_CHECKS and run.FIRST_CHECKS[0] in prompt and "SAME_MOMENT" not in prompt
    demo = run.Run(tmp_path, {**run.fresh_state("x"), "demo": True}, "none")
    demo.take_checks()
    assert "checks" not in demo.state


def test_a_repair_that_breaks_a_check_is_thrown_away(tmp_path):
    (tmp_path / "sites").mkdir()
    run.write_checks(["Wrong password works"], tmp_path / "sites")
    main = (ROOT / "demo_store/app/main.py").read_text()
    login = main[main.index("/api/login"):]
    broken = main.replace("/api/login", "/api/log-in-elsewhere")
    assert login and broken != main
    files = {"hunter/any/new_checks/check_1.py": GOOD, "hunter/any/new_tests/test_1.py": BAD, "fixer/any/app/main.py": broken + "\n",
             "judge/any/verdicts.json": json.dumps([{"id": "r1_hunter_1", "verdict": "real", "reason": "because"}])}  # fmt: skip
    site, state, _ = attack(tmp_path, "hunter", files)
    assert state["repairs"] and all("check_" in r["reason"] and not r["kept"] for r in state["repairs"]), state["repairs"]
    assert (site / "app/main.py").read_text() == main


def test_the_page_keeps_the_owners_bugs(page):  # noqa: F811
    assert page.get("/api/state").json()["checks"] == run.FIRST_CHECKS
    assert page.post("/api/check", json={"text": "  A code works   twice "}).status_code == 200
    assert page.get("/api/state").json()["checks"][-1] == "A code works twice"
    assert page.post("/api/check", json={"text": "   "}).status_code == 422
    page.post("/api/uncheck", json={"text": run.FIRST_CHECKS[0]})
    assert page.get("/api/state").json()["checks"] == [run.FIRST_CHECKS[1], "A code works twice"]
    assert page.post("/api/start", json={"idea": "x", "team": True, "strong": True}).status_code == 422


def test_the_page_shows_only_the_test_itself(page):  # noqa: F811
    test = run.with_fixture(LAST_ITEM.format(way="lock"))
    folder = saved(page.sites, "raced", findings=[{"id": "a", "file": "test_a.py", "agent": "hunter-v6", "round": 1, "title": "A", "status": "open", "reason": ""}],
                   checks=[{"id": "check_1", "text": "B", "status": "holds", "note": ""}])  # fmt: skip
    for name in ("bugs/test_a.py", "checks/test_check_1.py"):
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(test)
    shown = page.get("/api/run/raced").json()
    for code in (shown["findings"][0]["code"], shown["checks"][0]["code"]):
        assert "assert sold == 1" in code and "_Moment" not in code
