"""Can "ready for customers" be trusted? A clean site passes, each mistake is caught by its own check, and doubt never passes."""
import json
import shutil
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import ready
import run

ROOT = Path(__file__).resolve().parent.parent
GOOD = Path(__file__).parent / "ready_site"
sys.path.insert(0, str(ROOT / "site_parts"))
import guard  # noqa: E402

# Each mistake: the check that must notice it, and what is changed in the clean site.
MISTAKES = [
    {"bad_input": ("InPath(ge=1, le=10**12)", "InPath()"),
     "passwords": ('stored = slow(clean(account.password), secrets.token_hex(8))', 'stored = slow(clean(account.password), "same")'),
     "made_up": ('os.environ.get("SAMPLE_DATA") != "off" and not', "not"),
     "owner": ('"contact": os.environ.get("OWNER_CONTACT", "")', '"contact": "us"')},
    {"guessing": ("if wrong >= 4 else 0", "if wrong >= 400 else 0"),
     "passwords": ('con.execute("INSERT INTO sessions VALUES(?,?)", (quick(token), user))',
                   'con.execute("INSERT INTO sessions VALUES(?,?)", (quick(token), user)); con.execute("CREATE TABLE IF NOT EXISTS log(t)"); con.execute("INSERT INTO log VALUES(?)", (token,))'),
     "closed": ('@app.get("/api/items")', '@app.get("/site.env")\n    def oops():\n        return "ADMIN=1"\n\n    @app.get("/api/items")'),
     "crash": ('con.execute("COMMIT")', 'con.execute("COMMIT")\n            con.execute("PRAGMA foreign_keys=OFF"); con.execute("INSERT INTO sessions VALUES(hex(randomblob(9)), 999999)")')},
    {"login_needed": ('con.execute("DELETE FROM sessions WHERE token=?"', 'con.execute("SELECT 1 FROM sessions WHERE token=?"'),
     "many": ('    def items(user=Depends(user_of)):\n', '    def items(user=Depends(user_of)):\n        time.sleep(4)\n')},
]  # fmt: skip


def broken(folder, mistakes):
    shutil.copytree(GOOD, folder)
    main = folder / "app/main.py"
    text = main.read_text()
    for old, new in mistakes.values():
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    main.write_text(text)
    return folder


def test_the_clean_site_passes_and_each_mistake_is_caught(tmp_path):
    sites = [GOOD, *(broken(tmp_path / str(n), m) for n, m in enumerate(MISTAKES))]
    with ThreadPoolExecutor(2) as pool:
        clean, *bad = pool.map(ready.probe, sites)
    assert clean and {name: r for name, r in clean.items() if not r["ok"]} == {}
    assert set(clean) == {n for n in ready.CHECKS if n not in ready.ATTACKERS and n not in ("tests", "bugs", "yours", "secrets", "packages", "payments")}
    for mistakes, seen in zip(MISTAKES, bad):
        assert {name for name, r in seen.items() if r["ok"] is not True} == set(mistakes), seen


def state_for(code):
    return {"features": {"test_a.py": "pass"}, "findings": [], "tested": code, "quiet": {n: code for n in ready.ATTACKERS},
            "checks": [{"text": "x", "status": "holds"}]}  # fmt: skip


def all_seen(state, code):
    seen = {name: (True, "") for name in ready.CHECKS}
    return {**seen, **ready.from_attacks(state, code)}


def test_only_a_complete_result_for_this_exact_version_is_ready():
    assert ready.finish("now", all_seen(state_for("now"), "now"))["ready"]
    for spoil in (
        {"tested": "older"}, {"features": {"test_a.py": "fail"}}, {"features": {}}, {"quiet": {**state_for("now")["quiet"], "hunter-v6": "older"}},
        {"quiet": {}}, {"findings": [{"status": "open", "title": "t"}]}, {"checks": [{"text": "x", "status": "unclear"}]}, {"checks": []},
    ):  # fmt: skip
        assert not ready.finish("now", all_seen({**state_for("now"), **spoil}, "now"))["ready"], spoil
    for name in ready.CHECKS:  # a check that failed, could not run or is missing never counts as passed
        for result in ((False, ""), (None, "")):
            assert not ready.finish("now", {**all_seen(state_for("now"), "now"), name: result})["ready"]
        assert not ready.finish("now", {k: v for k, v in all_seen(state_for("now"), "now").items() if k != name})["ready"]


def test_a_bug_of_the_owner_fails_only_if_it_is_really_there():
    for status, expected in (("holds", True), ("fixed", True), ("not here", True), ("waiting", None), ("unclear", None), ("broken", False)):
        assert ready.from_attacks({"checks": [{"text": "x", "status": status}]}, "now")["yours"][0] is expected


def test_every_change_of_the_code_makes_the_result_old(tmp_path):
    site = tmp_path / "site"
    shutil.copytree(GOOD, site)
    code = ready.code_of(site)
    report = ready.finish(code, all_seen(state_for(code), code))
    assert ready.again(report, site, state_for(code))["ready"]
    assert not ready.again(report, site, {**state_for(code), "findings": [{"status": "open", "title": "t"}]})["ready"]
    (site / "app/__pycache__").mkdir()
    (site / "app/__pycache__/x.pyc").write_text("x")
    assert ready.code_of(site) == code
    (site / "app/static/index.html").write_text("changed")
    assert ready.again(report, site, state_for(code)) is None


def test_practice_payments_are_work_for_the_builder():
    for ok, listed in ((False, True), (None, False), (True, False)):
        report = ready.finish("now", {**all_seen(state_for("now"), "now"), "payments": (ok, "words")})
        assert bool(ready.for_builder(report)) is listed


def test_package_holes_never_pass_in_doubt():
    count = sum("==" in line for line in (ROOT / "requirements.txt").read_text().splitlines())
    assert ready.package_holes(lambda q: [{}] * count)[0] is True
    assert ready.package_holes(lambda q: [{"vulns": [{"id": "GHSA-1"}]}, *[{}] * (count - 1)])[0] is False
    assert ready.package_holes(lambda q: [{}])[0] is None

    def offline(q):
        raise OSError

    assert ready.package_holes(offline)[0] is None


def test_practice_payments_and_keys_are_found(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    (app / "main.py").write_text('CARDS = ["4242 4242 4242 4242"]')
    assert guard.practice_payments(app) == ["main.py"]
    assert not guard.practice_payments(GOOD / "app")
    assert not ready.secrets_in(tmp_path)
    (app / "main.py").write_text('KEY = "' + "AKIA" + "A" * 16 + '"')
    assert ready.secrets_in(tmp_path) == ["main.py"]


def test_a_site_with_practice_payments_does_not_open_for_everybody(tmp_path):
    import os
    import subprocess

    site = tmp_path / "site"
    shutil.copytree(GOOD, site)
    run.write_project(site, "Notes")
    (site / "app/pay.py").write_text('CARD = "4242424242424242"')
    env = {**os.environ, "PUBLIC_ADDRESS": "https://shop.example"}
    done = subprocess.run([sys.executable, "start.py", "8099"], cwd=site, env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 1 and "only practice" in done.stderr
    env["PUBLIC_ADDRESS"] = "http://shop.example"
    done = subprocess.run([sys.executable, "start.py", "8099"], cwd=site, env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 1 and "https://" in done.stderr


def test_copies_are_limited_and_a_damaged_one_is_refused(tmp_path):
    database, copies = tmp_path / "site.db", tmp_path / "copies"
    con = sqlite3.connect(database)
    con.executescript("CREATE TABLE t(x); INSERT INTO t VALUES(1)")
    con.commit()
    for _ in range(guard.KEEP_COPIES + 3):
        newest = guard.save_copy(database, copies)
    assert len(list(copies.iterdir())) == guard.KEEP_COPIES and newest.is_file()
    con.execute("DELETE FROM t")
    con.commit()
    con.close()
    damaged = tmp_path / "damaged.db"
    damaged.write_bytes(b"not a database at all" * 100)
    with pytest.raises(RuntimeError):
        guard.bring_back(damaged, database)
    aside = guard.bring_back(newest, database)
    with sqlite3.connect(database) as con:
        assert con.execute("SELECT * FROM t").fetchall() == [(1,)]
    assert (aside / "site.db").is_file()


# ---------- The run that attacks until nobody finds anything ----------


@pytest.fixture
def patient(tmp_path, monkeypatch):
    """A run with invented agents: `finds` says how many bugs each search brings."""
    site = tmp_path / "site"
    shutil.copytree(GOOD, site)
    (site / "tests").mkdir()
    state = {**run.fresh_state("Notes"), "built": True}
    it = run.Run(site, state, "claude")
    it.sent, it.finds, it.probes = [], [], []
    monkeypatch.setattr(it, "take_checks", lambda: state.update(checks=[{"text": "x", "status": "holds"}]))
    monkeypatch.setattr(it, "check_features", lambda: state.update(features={"a": "pass"}, tested=ready.code_of(site)))

    def attack():
        it.sent.append(it.hackers[0])
        bugs = it.finds.pop(0) if it.finds else 0
        for n in range(bugs):
            state["findings"].append({"id": f"{len(it.sent)}{n}", "status": "new", "title": "t", "file": "none.py", "agent": "hunter", "round": 1, "reason": ""})
        state["agents"].append({"agent": it.hackers[0], "round": state["round"], "ok": True, "seconds": 1})

    def fix():
        fresh = [f for f in state["findings"] if f["status"] == "new"]
        for f in fresh:
            f["status"] = "fixed"
        if fresh:
            (site / "app/fixed.py").write_text(f"# {len(it.sent)}")

    for name, does in (("attack", attack), ("fix", fix), ("prove", lambda: None), ("decide", lambda: None),
                       ("check_duplicates", lambda: None), ("settle_checks", lambda: None)):  # fmt: skip
        monkeypatch.setattr(it, name, does)

    def look(folder, state, ask=None):
        it.probes.append(1)
        code = ready.code_of(folder)
        return ready.finish(code, all_seen(state, code))

    monkeypatch.setattr(ready, "look", look)
    return it


def test_a_quiet_site_needs_all_three_attackers(patient):
    patient.make_ready()
    assert patient.sent == ready.ATTACKERS and patient.state["ready"]["ready"]


def test_a_repair_sends_everybody_again(patient):
    patient.finds = [0, 2]
    patient.make_ready()
    assert patient.sent == ["hunter", "hunter-v6", "browser-tester", "hunter", "hunter-v6"], "whoever waited longest goes next"
    assert patient.state["ready"]["ready"]


def test_a_site_that_never_gets_quiet_is_not_ready(patient):
    patient.finds = [1] * 99
    patient.make_ready()
    assert len(patient.sent) == ready.ROUNDS and not patient.state["ready"]["ready"]


def test_the_report_can_be_saved(patient):
    patient.make_ready()
    assert json.loads((patient.site / "results.json").read_text())["ready"]["steps"]
