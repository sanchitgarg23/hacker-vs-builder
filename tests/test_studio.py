"""The page (studio.py): does it start, show, stop and open runs, and refuse everybody else? Stand-in agents, no Claude usage."""
import json
import os
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import studio

ROOT = Path(__file__).resolve().parent.parent
MINE = {"x-studio": "1"}


@pytest.fixture
def page(tmp_path, monkeypatch):
    sites, fake = tmp_path / "sites", tmp_path / "fake"
    sites.mkdir(), fake.mkdir()
    monkeypatch.setattr(studio, "SITES", sites)
    monkeypatch.setenv("HVB_SITES", str(sites))
    monkeypatch.setenv("CLAUDE_BIN", str(ROOT / "tests/fake_claude.py"))
    monkeypatch.setenv("FAKE_DIR", str(fake))
    with TestClient(studio.make_app(), base_url="http://localhost", headers=MINE) as client:
        client.sites, client.fake = sites, fake
        yield client


def saved(sites, name="one", **more):
    state = {"idea": "A shop", "demo": False, "status": "finished", "message": "", "now": "", "started": "2026-01-01T10:00:00",
             "built": True, "round": 1, "features": {}, "findings": [], "repairs": [], "agents": [], **more}  # fmt: skip
    (sites / name / "app").mkdir(parents=True)
    (sites / name / "results.json").write_text(json.dumps(state))
    return sites / name


def wait_for(page, check, seconds=120):
    end = time.time() + seconds
    while time.time() < end:
        state = page.get("/api/state").json()
        if check(state):
            return state
        time.sleep(0.3)
    raise AssertionError(f"Waited too long: {state['job']}")


def test_an_idea_is_built_attacked_and_fixed(page):
    def prepare(agent, name, text):
        target = page.fake / agent / "any" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    for part in ("app/main.py", "app/static/index.html", "tests/test_store.py"):
        prepare("builder-v6", part, (ROOT / "demo_store" / part).read_text())
    prepare("hunter", "new_tests/test_1.py", (ROOT / "answer_key/test_answer.py").read_text())
    prepare("judge", "verdicts.json", json.dumps([{"id": "r1_hunter_1", "verdict": "real", "reason": "because"}]))
    prepare("fixer", "app/main.py", (ROOT / "answer_key/fixed_store/app/main.py").read_text())

    idea = "--demo is not an option here, but the start of an idea"
    assert page.post("/api/start", json={"idea": idea, "rounds": 1}).status_code == 202
    assert page.post("/api/start", json={"demo": True}).status_code == 409  # one run at a time
    site = wait_for(page, lambda s: s["job"]["site"])["job"]["site"]
    assert page.post("/api/open", json={"site": site}).status_code == 409  # not while the agents work on it
    wait_for(page, lambda s: not s["job"]["alive"])

    run = page.get(f"/api/run/{site}").json()
    assert (run["status"], run["idea"], run["demo"]) == ("finished", idea, False)
    assert run["counts"] == {"proven": 1, "fixed": 1, "open": 0, "false_alarms": 0, "duplicates": 0}
    assert "def test_" in run["findings"][0]["code"]
    log = "\n".join(run["log"])
    assert "Builder is working" in log and "Repair kept" in log and str(page.sites) not in log
    assert "6-digit code" in (page.fake / "builder-v6/prompt_1.txt").read_text()

    port = page.post("/api/open", json={"site": site}).json()["port"]
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as answer:
            assert answer.status == 200
        assert page.get("/api/state").json()["shown"] == {"site": site, "port": port}
    finally:
        page.post("/api/close")
    assert page.get("/api/state").json()["shown"] is None
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2)


@pytest.mark.parametrize("ctrl_c", [signal.default_int_handler, signal.SIG_IGN], ids=["terminal", "background"])
def test_a_run_can_be_stopped(page, tmp_path, monkeypatch, ctrl_c):
    slow = tmp_path / "slow_claude"
    slow.write_text('#!/bin/sh\nif [ "$1" = auth ]; then echo \'{"loggedIn": true}\'; else echo $$ >> "$FAKE_DIR/pids"; exec sleep 100; fi\n')
    slow.chmod(0o755)
    monkeypatch.setenv("CLAUDE_BIN", str(slow))
    before = signal.signal(signal.SIGINT, ctrl_c)  # the run inherits an ignored Ctrl-C
    try:
        page.post("/api/start", json={"idea": "A shop"})
    finally:
        signal.signal(signal.SIGINT, before)
    site = wait_for(page, lambda s: s["job"]["site"] and (page.fake / "pids").exists())["job"]["site"]
    page.post("/api/stop")
    wait_for(page, lambda s: not s["job"]["alive"], 30)
    run = page.get(f"/api/run/{site}").json()
    assert (run["status"], run["message"]) == ("stopped", "You stopped the run.")
    with pytest.raises(ProcessLookupError):
        os.kill(int((page.fake / "pids").read_text().split()[0]), 0)


def test_a_run_that_cannot_start_says_why(page):
    (page.fake / "signed_out").touch()
    page.post("/api/start", json={"idea": "A shop"})
    job = wait_for(page, lambda s: not s["job"]["alive"])["job"]
    assert job["site"] is None and "signed out" in job["lines"][-1]


def test_other_websites_can_do_nothing(page):
    assert page.post("/api/start", json={"demo": True}, headers={"x-studio": ""}).status_code == 403
    assert page.get("/api/state", headers={"host": "evil.example"}).status_code == 400
    allowed = page.options("/api/start", headers={"origin": "http://evil.example", "access-control-request-method": "POST",
                                                  "access-control-request-headers": "x-studio"})  # fmt: skip
    assert "access-control-allow-origin" not in allowed.headers
    assert page.get("/api/state").json()["job"] is None


@pytest.mark.parametrize("name", ["..", "../sites/one", "%2e%2e", "nothing", "one/app"])
def test_only_saved_sites_can_be_named(page, name):
    saved(page.sites)
    for path in ("open", "start", "settings"):
        assert page.post(f"/api/{path}", json={"site": name, "values": {}}).status_code == 404


def test_wrong_input_is_refused(page):
    for wish in ({"idea": "  "}, {"idea": "x" * 6001}, {"idea": "A shop", "rounds": 0}, {"idea": "A shop", "rounds": 99}):
        assert page.post("/api/start", json=wish).status_code == 422


def test_a_broken_folder_does_not_break_the_list(page):
    saved(page.sites)
    (page.sites / "broken").mkdir()
    (page.sites / "broken/results.json").write_text("{")
    assert [s["site"] for s in page.get("/api/state").json()["sites"]] == ["one"]
    assert page.get("/api/run/broken").status_code == 404


def test_a_run_that_was_cut_off_can_go_on(page):
    saved(page.sites, "old", status="running", updated="2026-01-01T10:01:00")
    saved(page.sites, "new", status="running", updated=time.strftime("%Y-%m-%dT%H:%M:%S"))
    status = {s["site"]: s["status"] for s in page.get("/api/state").json()["sites"]}
    assert status == {"old": "stopped", "new": "elsewhere"}
    assert page.post("/api/start", json={"site": "new"}).status_code == 409


def test_settings_are_saved_but_never_shown(page):
    site = saved(page.sites)
    (site / "app/main.py").write_text('import os\nA = os.environ.get("OWNER_EMAIL")\nB = os.environ["OWNER_PASSWORD"]\nC = os.getenv("SHOP")\n')
    names = [s["name"] for s in page.get("/api/run/one").json()["settings"]]
    assert names == ["OWNER_EMAIL", "OWNER_PASSWORD", "SHOP"]
    good = {"OWNER_EMAIL": "me@example.com", "OWNER_PASSWORD": "a=secret 1"}
    assert page.post("/api/settings", json={"site": "one", "values": good}).status_code == 200
    page.post("/api/settings", json={"site": "one", "values": {"OWNER_EMAIL": "", "SHOP": "Corner"}})  # empty keeps the old one
    assert (site / "site.env").read_text() == "OWNER_EMAIL=me@example.com\nOWNER_PASSWORD=a=secret 1\nSHOP=Corner\n"
    assert stat.S_IMODE((site / "site.env").stat().st_mode) == 0o600
    assert "secret 1" not in page.get("/api/run/one").text
    for bad in ({"PATH": "x"}, {"SHOP": "a\nPATH=x"}):
        assert page.post("/api/settings", json={"site": "one", "values": bad}).status_code == 422


def test_the_page_uses_nothing_from_outside(page):
    answer = page.get("/")
    assert answer.status_code == 200 and "default-src 'none'" in answer.headers["content-security-policy"]
    assert "innerHTML" not in answer.text and "insertAdjacentHTML" not in answer.text
    rest = answer.text
    for link in ("https://console.cloud.google.com/auth/clients", "https://dashboard.razorpay.com/signup"):  # only to click; nothing is loaded
        assert rest.count(f'link("{link}", ') == 1
        rest = rest.replace(f'link("{link}", ', "")
    assert set(re.findall(r"https?://[\w.]+", rest)) <= {"http://www.w3.org", "http://localhost"}


def test_a_finished_site_can_be_attacked_again(page):
    page.post("/api/start", json={"demo": True, "rounds": 1})
    site = wait_for(page, lambda s: not s["job"]["alive"])["job"]["site"]
    assert page.post("/api/start", json={"site": site, "rounds": 1}).status_code == 202
    wait_for(page, lambda s: not s["job"]["alive"])
    run = page.get(f"/api/run/{site}").json()
    assert (run["status"], run["round"], run["demo"]) == ("finished", 2, True)
    assert "Round 1 starts" in "\n".join(run["log"]) and "Round 2 starts" in "\n".join(run["log"])


def test_the_owner_can_have_a_site_improved_and_forget_it_later(page):
    for part in ("app/main.py", "app/static/index.html", "tests/test_store.py"):
        target = page.fake / "builder-v6/any" / part
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((ROOT / "answer_key/fixed_store" / part if part == "app/main.py" else ROOT / "demo_store" / part).read_text())
    folder = saved(page.sites)
    (folder / "app/main.py").write_text("old = True\n")
    wish = {"site": "one", "change": "--rounds is boring", "remember": True, "rounds": 1}
    assert page.post("/api/start", json=wish).status_code == 202
    wait_for(page, lambda s: not s["job"]["alive"])
    run = page.get("/api/run/one").json()
    assert (run["status"], run["changes"], run["change"]) == ("finished", ["--rounds is boring"], ""), run["log"]
    assert "POST /api/signup" in run["behind"]["addresses"] and any(t["name"] == "users" for t in run["behind"]["tables"])
    assert page.get("/api/state").json()["lessons"] == ["--rounds is boring"]
    assert page.post("/api/forget", json={"text": "--rounds is boring"}).status_code == 200
    assert page.get("/api/state").json()["lessons"] == []


def test_a_site_that_is_not_built_cannot_be_improved(page):
    saved(page.sites, built=False)
    assert page.post("/api/start", json={"site": "one", "change": "Better"}).status_code == 409


def test_google_keys_are_shared_by_all_sites_and_never_shown(page):
    for name in ("one", "two"):
        folder = saved(page.sites, name)
        (folder / "app/main.py").write_text('import os\nos.environ.get("GOOGLE_CLIENT_SECRET", "")\nos.environ.get("OWNER_EMAIL")\n')
    values = {"GOOGLE_CLIENT_SECRET": " made-up-value ", "OWNER_EMAIL": "me@example.com"}
    assert page.post("/api/settings", json={"site": "one", "values": values}).status_code == 200
    assert (page.sites / "google.env").read_text() == "GOOGLE_CLIENT_SECRET=made-up-value\n"
    assert stat.S_IMODE((page.sites / "google.env").stat().st_mode) == 0o600
    assert (page.sites / "one/site.env").read_text() == "OWNER_EMAIL=me@example.com\n"
    two = page.get("/api/run/two")
    assert {s["name"]: s["saved"] for s in two.json()["settings"]} == {"GOOGLE_CLIENT_SECRET": True, "OWNER_EMAIL": False}
    assert "made-up-value" not in two.text


def test_tables_are_counted_without_their_contents(page):
    folder = saved(page.sites)
    (folder / "data").mkdir()
    with sqlite3.connect(folder / "data/site.db") as con:
        con.executescript("CREATE TABLE people(name); INSERT INTO people VALUES('private name'),('b');")
    answer = page.get("/api/run/one")
    assert answer.json()["behind"]["tables"] == [{"name": "people", "rows": 2}] and "private name" not in answer.text


def test_the_files_of_a_site_are_a_complete_project(page, monkeypatch):
    folder = saved(page.sites)
    assert page.post("/api/files", json={"site": "one"}).status_code == 409
    for part in ("app", "tests"):
        shutil.copytree(ROOT / "demo_store" / part, folder / part, dirs_exist_ok=True)
    opened, real = [], subprocess.run
    monkeypatch.setattr(studio.subprocess, "run", lambda command, **more: opened.append(command) or real(["true"], **more))
    assert page.post("/api/files", json={"site": "one"}).status_code == 200
    assert opened == [["open", str(folder)]]
    assert page.get("/api/run/one").json()["behind"]["folder"] == str(folder)
    monkeypatch.undo()
    assert real([sys.executable, "-m", "pytest", "-q", "tests"], cwd=folder, capture_output=True).returncode == 0
    port = studio.free_port()
    site = subprocess.Popen([sys.executable, "start.py", str(port)], cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.time() + 20
        while not studio.answers(port) and time.time() < end:
            time.sleep(0.1)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as answer:
            assert answer.status == 200
        assert (folder / "data/site.db").is_file()
    finally:
        site.terminate()
        site.wait(10)


def test_only_a_site_from_an_idea_can_be_made_ready(page):
    saved(page.sites, "practice", demo=True)
    saved(page.sites, "own", project={"name": "x"})
    for wish in ({"demo": True}, {"site": "practice"}, {"site": "own"}):
        assert page.post("/api/start", json={**wish, "ready": True}).status_code == 409, wish
    assert page.get("/api/state").json()["job"] is None


def test_live_payment_keys_are_not_taken_here(page):
    folder = saved(page.sites)
    (folder / "app/pay.py").write_text('import os\nos.environ.get("RAZORPAY_KEY_ID")\nos.environ.get("RAZORPAY_KEY_SECRET")\n')
    for key, status in (("rzp_live_x", 422), (" rzp_live_x", 422), (" rzp_test_x ", 200)):
        assert page.post("/api/settings", json={"site": "one", "values": {"RAZORPAY_KEY_ID": key}}).status_code == status
    assert (folder / "site.env").read_text() == "RAZORPAY_KEY_ID=rzp_test_x\n"
