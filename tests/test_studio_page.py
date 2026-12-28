"""Does the page itself (studio.html) draw every kind of site? A real browser in the sealed container, with prepared answers."""
import json
import shutil
from pathlib import Path

import pytest

import browser
import design
import ready
from test_studio import page, saved  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
VISIT = '''
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
answers = json.loads(Path("/work/answers.json").read_text())
seen, forms = {}, []
with sync_playwright() as playwright:
    tab = playwright.chromium.launch(args=["--disable-dev-shm-usage"]).new_page()
    errors = []
    tab.on("pageerror", lambda error: errors.append(str(error)))
    def answer(route):
        path = route.request.url.split("localhost", 1)[1]
        if path == "/":
            route.fulfill(body=Path("/work/app/studio.html").read_text(), content_type="text/html")
        elif path in answers:
            route.fulfill(json=answers[path])
        else:
            route.fulfill(status=404, json={"detail": "nothing here"})
    tab.route("**/*", answer)
    for name in ("", *[p.rsplit("/", 1)[1] for p in answers if p.startswith("/api/run/")]):
        for width in (1280, 375):
            tab.set_viewport_size({"width": width, "height": 800})
            tab.goto("http://localhost/#" + ("/site/" + name if name else "/"))
            tab.reload()
            tab.wait_for_timeout(600)
            tab.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            seen[f"{name} {width}"] = {"text": tab.evaluate("document.body.innerText"), "error": tab.evaluate("document.getElementById('r-error').textContent"),
                                       "wide": tab.evaluate("document.documentElement.scrollWidth - innerWidth")}
    for address in ("check", "build", ""):
        tab.goto("http://localhost/#/" + address)
        tab.wait_for_timeout(400)
        folder, idea = tab.locator("#own-folder"), tab.locator("#idea")
        forms.append([folder.is_visible() and folder.bounding_box()["y"] < 800, idea.is_visible() and idea.bounding_box()["y"] < 800])
Path("/out/seen.json").write_text(json.dumps({"seen": seen, "errors": errors, "forms": forms}))
'''


CHECKS = {"holds": "Not here", "fixed": "Repaired here", "broken": "Found here", "not here": "Does not apply", "waiting": "Not checked yet", "unclear": "Not proven"}


@pytest.fixture
def drawn(page, tmp_path):  # noqa: F811
    finding = {"id": "r1_hunter_1", "file": "test_a.py", "agent": "hunter", "round": 1, "title": "A bug", "status": "fixed", "reason": "because"}
    look = {"look": 1, "score": 60, "passed": False, "fix": ["Larger text"], "views": [{"picture": "phone_1.jpg", "address": "start page", "too_wide": 0}],
            "checks": [{"check": name, "points": 1, "why": "seen"} for name in design.CHECKS]}  # fmt: skip
    saved(page.sites, "plain")
    saved(page.sites, "found", findings=[finding, {**finding, "id": "b", "status": "open"}], needs="- One thing", changes=["More colour"])
    saved(page.sites, "judged", design=[look, {**look, "look": 2, "thrown_away": True}])
    saved(page.sites, "checked", checks=[{"id": f"check_{n}", "text": f"Mistake {status}", "status": status, "note": "why"} for n, status in enumerate(CHECKS)])
    saved(page.sites, "stopped", status="stopped", message="Docker is not running.", built=False, round=0)
    for name, result in (("ready", "ok"), ("unready", "bad")):
        code = ready.code_of(page.sites / "plain")  # these sites have no code yet, so all have the same fingerprint
        state = {"features": {"a": "pass"}, "findings": [], "tested": code, "quiet": {a: code for a in ready.ATTACKERS}, "checks": [{"text": "x", "status": "holds", "id": "c", "note": ""}]}
        seen = {**{n: (True, "seen") for n in ready.CHECKS}, "payments": (result == "ok" or None, "never tried"), "headers": (result == "ok" or None, "seen")}
        saved(page.sites, name, **state, ready=ready.finish(code, seen))
    saved(page.sites, "changed", **state, ready=ready.finish("older", {n: (True, "") for n in ready.CHECKS}))
    own = {"name": "x", "source": "/a/x", "about": "", "start": "", "left_out": [[".env", "may hold secrets"]], "own_results": {"pass": 2, "fail": 0, "invalid": 1},
           "plan": {"root": ".", "start": "main:app", "env": {}, "routes": []}}  # fmt: skip
    folder = saved(page.sites, "own", project=own)
    (folder / "app/main.py").write_text("new = 1\n")
    (folder / "original").mkdir()
    (folder / "original/main.py").write_text("old = 1\n")
    saved(page.sites, "own-stopped", status="stopped", message="It does not start.", built=False, round=0, project={**own, "plan": None})
    answers = {path: page.get(path).json() for path in ["/api/state", *[f"/api/run/{f.name}" for f in page.sites.iterdir()]]}
    (tmp_path / "page/app").mkdir(parents=True)
    shutil.copy(ROOT / "studio.html", tmp_path / "page/app")
    code, output, made = browser.run_sealed(tmp_path / "page", {"visit.py": VISIT.encode(), "answers.json": json.dumps(answers).encode()}, ["visit.py"], 90)
    assert "seen.json" in made, output
    return json.loads(made["seen.json"])


def test_every_kind_of_site_is_drawn_completely(drawn):
    assert drawn["errors"] == [] and len(drawn["seen"]) == 22
    for name, view in drawn["seen"].items():
        assert view["error"] == "", name
        assert view["wide"] <= 0, name
        assert name.startswith(" ") or "What happened" in view["text"] and "False alarms" in view["text"], name
    text = {name.split()[0]: view["text"] for name, view in drawn["seen"].items() if not name.startswith(" ")}
    assert "How it looks" not in text["plain"] and "60" in text["judged"] and "Larger text" in text["judged"]
    assert "22 of 22 checks pass" in text["ready"] and "Not ready yet" not in text["ready"] and "Go on until" not in text["ready"]
    assert "Not ready yet" in text["unready"] and "What needs a decision from you" in text["unready"] and "Go on until it is ready" in text["unready"]
    assert "Not known any more" in text["changed"] and "Not checked yet" in text["plain"] and "real customers" not in text["own"].split("Everything runs")[0]
    assert "+new = 1" in text["own"] and "may hold secrets" in text["own"] and "Put the repairs into my project" in text["own"]
    assert all(tag in text["checked"] for tag in CHECKS.values()) and "Bugs you found before" not in text["plain"]
    assert "An invented card number" in drawn["seen"][" 375"]["text"]
    assert "Open the site" not in text["own"] and "What is wrong or missing?" not in text["own"] and "What is wrong or missing?" in text["plain"]


def test_the_first_screen_of_a_phone_offers_both_ways_to_start(drawn):
    assert "Find bugs in my project" in drawn["seen"][" 375"]["text"] and "Build a new website" in drawn["seen"][" 375"]["text"]
    assert drawn["forms"] == [[True, False], [False, True], [False, True]], "one form at a time, and the last one is remembered"
