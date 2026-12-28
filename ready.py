"""Is a site ready for real customers? Fixed checks, no AI, and one clear answer.

    python ready.py sites/SITE_FOLDER

It opens a copy of the site in a sealed container, the way a host would, and tries to break it. Together with the result of
the attacks this gives "ready" only if every single check passes. A check that could not run does not count as passed.
`python run.py --continue sites/SITE_FOLDER --ready` also lets the agents repair what fails and attack until they find nothing.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import project
import referee

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "site_parts"))
import guard  # noqa: E402
import real_payments  # noqa: E402

PARTS = [HERE / "site_parts/guard.py", HERE / "site_parts/start.py"]
PROBE = HERE / "ready_files/probe.py"
ATTACKERS = ["hunter", "hunter-v6", "browser-tester"]  # each must find nothing in the site exactly as it is now
ROUNDS = 9  # of attack, at most, in one run
REPAIRS = 3  # times that failed safety checks go to the Builder, at most, in one run
KNOWN_HOLES = "https://api.osv.dev/v1/querybatch"

# name: (title, who can repair it)
CHECKS = {
    "starts": ("It opens the way a host would open it", "builder"),
    "tests": ("Everything it promises still works", "attack"),
    "bugs": ("No known bug is left", "attack"),
    "yours": ("None of the bugs you found yourself", "attack"),
    "hunter": ("The Hunter found nothing in this exact version", "attack"),
    "hunter-v6": ("The stronger Hunter found nothing in this exact version", "attack"),
    "browser-tester": ("The Browser Tester found nothing in this exact version", "attack"),
    "bad_input": ("Bad input does not crash it", "builder"),
    "login_needed": ("Private pages refuse ended and invented logins", "builder"),
    "guessing": ("Passwords cannot be guessed by trying", "builder"),
    "passwords": ("A stolen database shows no passwords or logins", "builder"),
    "headers": ("The browser is told to block foreign scripts", "maker"),
    "closed": ("Code, data and technical pages are closed", "builder"),
    "too_big": ("Huge requests are refused", "maker"),
    "many": ("40 people can use it at the same moment", "builder"),
    "crash": ("Nothing is lost when it stops suddenly", "builder"),
    "copies": ("The database is copied every day and can be put back", "maker"),
    "made_up": ("It opens without made-up products, people or reviews", "builder"),
    "owner": ("It says who runs it, with privacy, terms and contact", "builder"),
    "secrets": ("No secret keys in the code", "builder"),
    "packages": ("No known security holes in the packages it uses", "maker"),
    "payments": ("Payments are real, or it takes none", "owner"),
}
STEPS = [  # what no program on this computer can do or see
    "Fill in your name and contact, and the login of the administrator, under Site settings and later at your host.",
    "Put it on a host that adds HTTPS, and set PUBLIC_ADDRESS there to your address.",
    "If it takes payments: get your Razorpay account approved for live payments, and set the live keys at your host, not here.",
    "If other people sell on it: all money goes to your Razorpay account. Paying sellers their share needs Razorpay Route, where each seller is checked. That is not built in.",
    "Read the privacy and terms pages yourself. AI wrote them, and the law where you live decides what they must say.",
    "Keep some copies of the database on another computer. The daily copies lie next to the site.",
    "If it holds money, health data or anything about children, pay a security tester to look at it first.",
]


def code_of(site):
    """A fingerprint of everything that runs. Any change makes earlier results old."""
    app, all_of_it = Path(site) / "app", hashlib.sha256()
    files = [f for f in sorted(app.rglob("*")) if f.is_file() and "__pycache__" not in f.parts and f.suffix not in (".pyc", ".db")]
    for name, file in [*((str(f.relative_to(app)), f) for f in files), *((f.name, f) for f in PARTS)]:
        content = file.read_bytes()
        all_of_it.update(f"{name}\0{len(content)}\0".encode() + content)
    return all_of_it.hexdigest()[:16]


def probe(site):
    """Open a copy of the site in the sealed container and try the checks that need it running."""
    image = referee.prepare()
    with tempfile.TemporaryDirectory(prefix="hvb-ready-") as name:
        folder = Path(name).resolve()
        work, out, data = folder / "work", folder / "out", folder / "data"
        for part in (work, out, data):
            part.mkdir()
        referee.copy_app(Path(site) / "app", work / "app")
        for file in (*PARTS, PROBE):
            shutil.copy(file, work)
        box = referee.CONTAINER_PREFIX + "ready-" + folder.name[-8:].lower().replace("_", "x")
        try:
            done = subprocess.run(
                ["docker", "run", "--rm", "--init", "--name", box, "--network", "none", "--memory", "1g", "--cpus", "2",
                 "--pids-limit", "512", "--read-only", "--tmpfs", "/tmp:size=128m", "--cap-drop", "ALL",
                 "--security-opt", "no-new-privileges", "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
                 "--volume", f"{work}:/work:ro", "--volume", f"{out}:/out", "--volume", f"{data}:/data",
                 image, "python", "/work/probe.py"],
                capture_output=True, text=True, errors="replace", timeout=600,
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            return {}
        finally:
            referee.docker("rm", "--force", box)
        if done.returncode == 125:
            raise referee.DockerProblem("Docker could not start the container:\n" + done.stderr[-2000:])
        try:
            return json.loads((out / "probe.json").read_text())
        except (OSError, ValueError):
            referee.check_docker()
            return {}


def secrets_in(site):
    found = []
    for file in sorted((Path(site) / "app").rglob("*")):
        if file.is_file() and file.suffix in (".py", ".html", ".js", ".json", ".sql", ".txt", ".css"):
            if project.SECRET_TEXT.search(file.read_text(errors="replace")):
                found.append(file.name)
    return found


def package_holes(ask=None):
    """Ask the public OSV list about each package and version. Only their public names are sent."""
    pinned = [line.strip().split("==") for line in (HERE / "requirements.txt").read_text().splitlines() if "==" in line]
    questions = [{"package": {"name": name, "ecosystem": "PyPI"}, "version": version} for name, version in pinned]
    try:
        if ask is None:
            import httpx

            reply = httpx.post(KNOWN_HOLES, json={"queries": questions}, timeout=20)
            reply.raise_for_status()
            answers = reply.json()["results"]
        else:
            answers = ask(questions)
        if len(answers) != len(pinned):
            raise ValueError("the answer is not complete")
    except Exception as problem:
        return None, f"The public list could not be asked: {type(problem).__name__}. Try again with internet."
    bad = [f"{name} {version}: {', '.join(hole['id'] for hole in answer['vulns'])}"
           for (name, version), answer in zip(pinned, answers) if answer and answer.get("vulns")]  # fmt: skip
    return not bad, "; ".join(bad) if bad else f"{len(pinned)} packages, none with a known hole today."


def payments_of(site):
    """Real payments count only after a whole purchase with Razorpay's own test mode, which moves no money."""
    kind = guard.payments(Path(site) / "app")
    if kind == "practice":
        return False, ("The payments are only practice: anybody could buy with the test card and pay nothing. "
                       "The site refuses to open for everybody until Razorpay is connected with app/real_payments.py.")  # fmt: skip
    if kind == "none":
        return True, "It takes no payments."
    if real_payments.tried(Path(site) / "data/site.db"):
        return True, "Razorpay is connected, and a whole purchase in its test mode worked. It opens only with your live keys."
    return None, ("Razorpay is connected, but never tried with Razorpay itself. Put your test keys (they begin with rzp_test_) into "
                  "Site settings, open the site and buy something once. Test mode moves no real money.")  # fmt: skip


def from_attacks(state, code):
    """What the tests and the agents showed, but only for exactly this version."""
    features, findings, quiet = state.get("features", {}), state.get("findings", []), state.get("quiet", {})
    bad = [name for name, result in features.items() if result != "pass"]
    waiting = [f["title"] for f in findings if f["status"] in ("open", "proven", "new")]
    checks = state.get("checks", [])
    here = [c["text"] for c in checks if c["status"] == "broken"]
    unsure = [c["text"] for c in checks if c["status"] not in ("holds", "fixed", "not here", "broken")]
    same = state.get("tested") == code
    seen = {
        "tests": (None, "The tests have not run on this version yet.") if not features or not same
        else (not bad, "Not passing: " + ", ".join(bad) if bad else f"All {len(features)} test files pass."),
        "bugs": (not waiting, "Still open: " + "; ".join(waiting) if waiting else "Every bug that was proven is repaired."),
        "yours": (False, "Found here: " + " ".join(here)) if here
        else (None, "Not proven yet: " + " ".join(unsure) if unsure else "They have not been checked here yet.") if unsure or not checks
        else (True, "Each one has a test that passes, or does not apply here."),
    }  # fmt: skip
    for name in ATTACKERS:
        done = quiet.get(name)
        seen[name] = (True, "It searched the whole site and found no real bug.") if done == code else (
            None, "The site changed after its last search." if done else "It has not come back empty-handed yet.")  # fmt: skip
    return seen


def look(site, state, ask=None):
    """Every check and the answer. Also says which version of the site it is about."""
    code, seen = code_of(site), {}
    seen.update(from_attacks(state, code))
    seen.update({name: (found["ok"], found["seen"]) for name, found in probe(site).items()})
    leaks = secrets_in(site)
    seen["secrets"] = not leaks, "Keys were found in: " + ", ".join(leaks) if leaks else "None were found."
    seen["packages"] = package_holes(ask)
    seen["payments"] = payments_of(site)
    return finish(code, seen)


def finish(code, seen):
    checks = []
    for name, (title, who) in CHECKS.items():
        ok, words = seen.get(name, (None, "This check did not run."))
        if name == "payments" and ok is False:
            who = "builder"  # connecting Razorpay is work for the Builder. Trying it is up to the owner
        checks.append({"name": name, "title": title, "who": who, "result": "ok" if ok is True else "bad" if ok is False else "unknown", "seen": words})
    return {"code": code, "when": datetime.now().isoformat(timespec="seconds"), "checks": checks,
            "ready": all(c["result"] == "ok" for c in checks), "steps": STEPS}  # fmt: skip


def again(report, site, state):
    """The same report with today's results of the attacks. They are cheap to read; the rest stays if the code is the same."""
    code = code_of(site)
    if not report or report["code"] != code:
        return None
    seen = {c["name"]: ({"ok": True, "bad": False}.get(c["result"]), c["seen"]) for c in report["checks"]}
    return {**finish(code, {**seen, **from_attacks(state, code)}), "when": report["when"]}


def for_builder(report):
    """The failed checks that the Builder can repair, in words that it can work with."""
    return "\n\n".join(f"### {c['title']}\n{c['seen']}" for c in report["checks"] if c["who"] == "builder" and c["result"] == "bad")


def words(report):
    good = sum(c["result"] == "ok" for c in report["checks"])
    if report["ready"]:
        return f"Ready: all {good} checks pass"
    return f"Not ready: {good} of {len(report['checks'])} checks pass"


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    site = Path(sys.argv[1]).resolve()
    try:
        state = json.loads((site / "results.json").read_text())
        if state.get("project"):
            sys.exit("This works for sites that were made here, not for your own project yet.")
        report = look(site, state)
    except (OSError, ValueError):
        sys.exit(f"{site} is not a finished site.")
    except referee.DockerProblem as problem:
        sys.exit(str(problem))
    marks = {"ok": "  ok ", "bad": " BAD ", "unknown": "  ?  "}
    for c in report["checks"]:
        print(f"{marks[c['result']]} {c['title']}\n        {c['seen']}")
    print("\n" + words(report))
    print("\nOnly you can do this:\n" + "\n".join("- " + step for step in STEPS))
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
