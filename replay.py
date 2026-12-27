"""Watch the hack: replay the test that proved a bug, on the site from before the fix and on the fixed one.

    python replay.py SITE_FOLDER BUG_ID

Nothing is staged and no AI is asked. The test runs again in the referee's sealed container, and every request that it
sends is written down. Steps with the same answer on both sites are the normal way. The attack is where the answers part.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from ast import get_docstring, parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import project
import referee

HERE = Path(__file__).resolve().parent
RECORDER = HERE / "replay_files/recorder.py"
ENTRY = re.compile(r"/(sign-?up|register|log-?in|sign-?in)/?$")
WRITES = ("POST", "PUT", "PATCH", "DELETE")
TOO_OLD = "This bug was fixed before the program started to keep the site from before each fix, so it cannot be replayed."


class NoReplay(Exception):
    """This bug cannot be replayed. The message says why."""


def keep_versions(site, name, old_app, new_app):
    """Save the site from just before and just after a repair."""
    for version, app in (("old", old_app), ("new", new_app)):
        folder = site / "replay" / name / version
        folder.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(folder / "app", ignore_errors=True)
        referee.copy_app(app, folder / "app")


def record(site, test, plan=None):
    """Run a test like the referee does. Returns the result, its reason and the steps."""
    if plan:
        code, output, made = project.run_sealed(site / "app", plan, project.bug_files(test, "\n\n" + RECORDER.read_text()), project.BUG_COMMAND)
        try:
            return *referee.combine(json.loads(made["result.json"])), json.loads(made["steps.json"])
        except (KeyError, ValueError):
            referee.check_docker()
            return "invalid", "The test did not finish.", []
    name = referee.CONTAINER_PREFIX + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="hvb-replay-") as folder:
        work, out = Path(folder).resolve() / "work", Path(folder).resolve() / "out"
        (work / "tests").mkdir(parents=True)
        out.mkdir()
        referee.copy_app(site / "app", work / "app")
        (work / "conftest.py").write_text((referee.FILES / "conftest.py").read_text() + "\n\n" + RECORDER.read_text())
        shutil.copy(referee.FILES / "pytest.ini", work)
        shutil.copy(test, work / "tests/test_file.py")
        command = [
            "docker", "run", "--rm", "--init", "--name", name, "--network", "none",
            "--memory", "512m", "--memory-swap", "512m", "--cpus", "1", "--pids-limit", "128",
            "--read-only", "--tmpfs", "/tmp:size=128m", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
            "--volume", f"{work}:/work:ro", "--volume", f"{out}:/out", referee.prepare(),
            "timeout", "--kill-after=2", "60", "python", "-m", "pytest", "-c", "/work/pytest.ini", "tests/test_file.py",
        ]  # fmt: skip
        try:
            subprocess.run(command, capture_output=True, timeout=90)
            result, detail = referee.combine(json.loads((out / "result.json").read_text()))
            return result, detail, json.loads((out / "steps.json").read_text())
        except (OSError, ValueError, subprocess.TimeoutExpired):
            referee.check_docker()
            return "invalid", "The test did not finish.", []
        finally:
            referee.docker("rm", "--force", name)


# ---------- Comparing answers ----------


def leaves(value, path=()):
    """Every single value in an answer, by its place."""
    if isinstance(value, dict):
        found = {path: "{}"}
        for key, inner in value.items():
            found.update(leaves(inner, (*path, str(key))))
        return found
    if isinstance(value, list):
        found = {(*path, "number of entries"): len(value)}
        for number, inner in enumerate(value):
            found.update(leaves(inner, (*path, number)))
        return found
    return {path: value}


def same_step(a, b):
    return a["kind"] == b["kind"] and (a["kind"] == "database" or (a["method"], len(a["path"].split("/"))) == (b["method"], len(b["path"].split("/"))))


def differences(old, new, again):
    """Places where the answers differ, without values that change in every run, such as tokens and times."""
    if old["kind"] == "database":
        return []
    a, b, c = leaves(old["got"]), leaves(new["got"]), leaves(again["got"]) if again else {}
    moving = {place for place in {*a, *c} if a.get(place) != c.get(place)} if again else set()
    found = [(place, a.get(place), b.get(place)) for place in dict.fromkeys([*a, *b]) if place not in moving and a.get(place) != b.get(place)]
    return [("status", old["status"], new["status"])] * (old["status"] != new["status"]) + found


# ---------- Plain words ----------


def words(name):
    return re.sub(r"[_-]+", " ", str(name)).strip()


def shown(key, value):
    """One value for people. Money in dollars, no passwords and no full card numbers."""
    key = str(key).lower()
    if value is None or value == "":
        return "nothing"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if re.search(r"password|token|cvc|cvv|security", key):
        return "•••"
    if key.endswith("cents") and isinstance(value, int):
        return f"{'-' if value < 0 else ''}${abs(value) / 100:,.2f}"
    if isinstance(value, float) and value > 1e9:
        return "a time"
    text = str(value)
    if re.fullmatch(r"[\d ]{13,23}", text) and len(text.replace(" ", "")) >= 13:
        return "card ending " + text.replace(" ", "")[-4:]
    if any(ord(sign) < 32 for sign in text):
        text = repr(text)
    return text if len(text) <= 120 else text[:117] + "…"


def label(place):
    parts = [f"entry {part + 1}" if isinstance(part, int) else words(re.sub(r"_?cents$", "", part) or "amount") for part in place]
    return ", ".join(parts) or "the answer"


def details(sent):
    if isinstance(sent, dict):
        return [[label(place), shown(place[-1], value)] for place, value in leaves(sent).items() if place and value != "{}"][:14]
    return [["text", shown("", sent)]] if sent else []


def person(email):
    name = email.split("@")[0]
    number = re.fullmatch(r"user(\d+)", name)
    return f"Person {number[1]}" if number else words(name).capitalize() or "Somebody"


def tell(steps):
    """Who does what, in plain words."""
    people, told = {}, []
    for step in steps:
        if step["kind"] == "database":
            told.append({"who": "The test", "does": "prepares the saved data directly", "with": [["database", step["statement"]]], "technical": step["statement"]})
            continue
        sent, got = step["sent"], step["got"]
        path = step["path"].split("?")[0]
        parts = [part for part in path.split("/") if part and part != "api"]
        email = sent.get("email") if isinstance(sent, dict) else None
        token = got.get("token") if isinstance(got, dict) else None
        if token and email:
            people["Bearer " + str(token)] = person(str(email))
        who = people.get(step["login"]) or ("Somebody with an invalid login" if step["login"] else "A visitor without login")
        if ENTRY.search(path) and email:
            who, does = person(str(email)), "logs in" if re.search("log-?in|sign-?in", path) else "signs up"
        elif path == "/api/logout":
            does = "logs out"
        else:
            verb = {"GET": "looks at", "POST": "sends", "PUT": "saves", "PATCH": "changes", "DELETE": "deletes"}.get(step["method"], step["method"])
            does = f"{verb} “{' › '.join(words(part)[:40] for part in parts) or 'the page'}”"
        if step.get("together") is not None:
            does += ", at the same moment" + (" as the one before" if step["together"] else "")
        told.append({"who": who, "does": does, "with": details(sent), "technical": f"{step['method']} {step['path'][:300]}"})
    return told


def answer_words(step):
    if step is None or step["kind"] == "database":
        return ""
    status, got = step["status"], step["got"]
    why = got.get("detail") if isinstance(got, dict) else ""
    why = f": {why}" if isinstance(why, str) and why else "."
    if status >= 500:
        return "The site crashes."
    if status == 401:
        return "The site refuses and asks for a login" + why
    if status >= 400:
        return "The site refuses" + why
    return "The site shows it." if step["method"] == "GET" else "The site accepts it."


# ---------- The replay ----------


def compare(old, new, again):
    """The story: steps with their answers on both sites, and where the attack begins."""
    parts_at, notes = None, {}
    for number, (a, b) in enumerate(zip(old, new)):
        if not same_step(a, b):
            parts_at = number if parts_at is None else parts_at
            break
        other = again[number] if number < len(again) and same_step(a, again[number]) else None
        found = differences(a, b, other)
        if found:
            notes[number] = found
            parts_at = number if parts_at is None else parts_at
    if parts_at is None and len(old) != len(new):
        parts_at = min(len(old), len(new))
    begins = parts_at
    refused = begins is not None and begins < min(len(old), len(new)) and old[begins].get("status") != new[begins].get("status")
    if begins is not None and begins < len(old) and old[begins].get("method") not in WRITES and not refused:
        # Looking only shows the damage. The attack is the last thing that was sent before.
        begins = next((n for n in range(begins - 1, -1, -1) if old[n].get("method") in WRITES
                       and not ENTRY.search(old[n]["path"])), begins)  # fmt: skip
    steps, told_old, told_new = [], tell(old), tell(new)
    for number in range(max(len(old), len(new))):
        a, b = old[number] if number < len(old) else None, new[number] if number < len(new) else None
        together = bool(a and b and same_step(a, b))
        if a and b and not together:
            b = None  # the test went another way on the fixed site
        story = told_old[number] if a else told_new[number]
        changed = [[label(place) if place != "status" else "answer code", shown(place[-1] if place and place != "status" else "", x),
                    shown(place[-1] if place and place != "status" else "", y)] for place, x, y in notes.get(number, []) if "{}" not in (x, y)]  # fmt: skip
        steps.append({**story, "attack": begins is not None and number >= begins, "changed": changed[:6],
                      "old": {"status": a.get("status"), "words": answer_words(a)} if a else None,
                      "new": {"status": b.get("status"), "words": answer_words(b)} if b else None})  # fmt: skip
    return steps


def reason_of(detail):
    """The sentence that the test itself gives for its failure."""
    found = re.search(r"^E\s+AssertionError: (.+)$", detail, re.M) or re.search(r"^E\s+(assert .+)$", detail, re.M)
    return found[1].strip()[:300] if found else ""


def stamp(*places):
    digest = hashlib.sha256()
    for place in places:
        for file in sorted(place.rglob("*")) if place.is_dir() else [place]:
            if file.is_file() and "__pycache__" not in file.parts:
                digest.update(str(file.relative_to(place)).encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def replay(site, finding):
    """Everything that the page needs to show one hack."""
    site = Path(site).resolve()
    test = site / "bugs" / Path(finding["file"]).name
    if "_browser_tester_" in test.name:
        raise NoReplay("This bug is about how the page looks or works in a browser. Only attacks on the server can be replayed so far.")
    if finding["status"] != "fixed":
        raise NoReplay("Only a repaired bug can be replayed, because the replay compares the site before and after the repair.")
    versions = site / "replay" / Path(finding.get("versions") or "-").name
    if not (versions / "old/app").is_dir() or not (versions / "new/app").is_dir():
        raise NoReplay(TOO_OLD)
    saved, now = test.with_suffix(".replay.json"), stamp(test, versions, site / "app", RECORDER, Path(__file__).resolve())
    try:
        known = json.loads(saved.read_text())
        if known["stamp"] == now:
            return known
    except (OSError, ValueError, KeyError, TypeError):
        pass
    plan = (json.loads((site / "results.json").read_text()).get("project") or {}).get("plan") if (site / "results.json").is_file() else None
    changed_later = stamp(site / "app") != stamp(versions / "new/app")
    places = [versions / "old", versions / "old", versions / "new"] + ([site] if changed_later else [])
    with ThreadPoolExecutor(referee.WORKERS) as pool:
        runs = list(pool.map(lambda place: record(place, test, plan), places))
    (old_result, old_detail, old), (_, _, again), (new_result, _, new) = runs[:3]
    if old_result != "fail" or new_result != "pass":
        raise NoReplay(f"The replay did not repeat the proof: before the fix the test gives {old_result}, after it {new_result}.")
    text = get_docstring(parse(test.read_text(errors="replace"))) or ""
    story = {
        "stamp": now, "title": finding["title"], "explained": " ".join(text.split("\n", 1)[1].split()) if "\n" in text else "",
        "steps": compare(old, new, again), "worked": reason_of(old_detail),
        "today": runs[3][0] if changed_later else "pass",
    }  # fmt: skip
    saved.write_text(json.dumps(story, indent=1))
    return story


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    site = Path(sys.argv[1])
    try:
        findings = json.loads((site / "results.json").read_text())["findings"]
        finding = next((f for f in findings if f["id"] == sys.argv[2]), None)
        if not finding:
            sys.exit("There is no such bug. This site has: " + (", ".join(f["id"] for f in findings) or "none"))
        story = replay(site, finding)
    except (OSError, ValueError):
        sys.exit(f"{site} is not a site folder: it has no readable results.json.")
    except (NoReplay, referee.DockerProblem) as problem:
        sys.exit(str(problem))
    print(story["title"], end="\n\n")
    attack = False
    for number, step in enumerate(story["steps"], 1):
        if step["attack"] and not attack:
            attack = True
            print("\nTHE HACK")
        print(f"{number}. {step['who']} {step['does']}" + "".join(f"\n     {name}: {value}" for name, value in step["with"]))
        if step["attack"]:
            print(f"   before the fix: {(step['old'] or {}).get('words') or 'not reached'}\n   after the fix:  {(step['new'] or {}).get('words') or 'not reached'}")
            for name, old, new in step["changed"]:
                print(f"     {name}: {old} -> {new}")
    print(f"\nBefore the fix the hack worked: {story['worked']}\nAfter the fix the same steps end well.")
    print("On the site as it is today: " + ("they end well too." if story["today"] == "pass" else "NOT SAFE, the test gives " + story["today"]))


if __name__ == "__main__":
    main()
