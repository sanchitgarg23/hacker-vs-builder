"""Does a team of specialist agents find more bugs than one general agent?

    python benchmark.py --dry-run     stand-in agents, no Claude usage
    python benchmark.py               run what is missing
    python benchmark.py --report      show the results so far

--apps gym,food and --repeats 1 run a part of it, and so does --setups "One agent,Team".
--hard uses the one large app with 12 bugs. It has its own results.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import referee
from run import Stop, attack_prompt, call_agent, check_claude, find_claude, prepare_folder, stop_agents, title_of

HERE = Path(__file__).resolve().parent
APPS, ANSWERS = HERE / "benchmark/apps", HERE / "benchmark/answers"
RESULTS = Path(os.environ.get("HVB_BENCHMARK_RESULTS", HERE / "benchmark/results"))
APP_NAMES = ["gym", "food", "tickets", "tasks"]
REPEATS = 3
MAX_FINDINGS = 10
MINUTES = None  # None: the normal time limit of run.py
WORKERS = 3

# Every run has a slot: which agent it is, and on which model.
GENERAL = {f"general-{n}": ("general-hunter", "opus") for n in range(1, 5)}
TEAM = {name: (name, "opus") for name in ("access-hacker", "input-hacker", "logic-hacker", "bug-finder")}
CHEAP = {"general-cheap": ("general-hunter", "sonnet")}
SLOTS = {**GENERAL, **TEAM, **CHEAP}
SETUPS = {
    "One agent": ["general-1"],
    "Same agent x4": list(GENERAL),
    "Team": list(TEAM),
    "One cheap agent": list(CHEAP),
}


def use_hard_test():
    """The second benchmark: another app, more findings, more time, its own results."""
    global APPS, ANSWERS, RESULTS, APP_NAMES, MAX_FINDINGS, MINUTES
    APPS, ANSWERS = HERE / "benchmark/hard/apps", HERE / "benchmark/hard/answers"
    RESULTS = Path(os.environ.get("HVB_BENCHMARK_RESULTS", HERE / "benchmark/hard/results"))
    APP_NAMES, MAX_FINDINGS, MINUTES = ["market"], 15, 30


# ---------- Saved runs ----------


def run_folder(app, repeat, slot):
    return RESULTS / app / f"repeat_{repeat}" / slot


def load(app, repeat, slot):
    try:
        return json.loads((run_folder(app, repeat, slot) / "run.json").read_text())
    except (OSError, ValueError):
        return None


def save(entry):
    file = run_folder(entry["app"], entry["repeat"], entry["slot"]) / "run.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_suffix(".new")
    temporary.write_text(json.dumps(entry, indent=2))
    temporary.replace(file)


def is_done(entry):
    return entry is not None and entry["status"] in ("finished", "timed out")


def fingerprint():
    """Changes when anything changes that could change a result."""
    task = [SLOTS, MAX_FINDINGS, attack_prompt("", MAX_FINDINGS)] + ([MINUTES] if MINUTES else [])
    digest = hashlib.sha256(json.dumps(task).encode())
    agents = {HERE / ".claude/agents" / f"{agent}.md" for agent, _ in SLOTS.values()}
    files = sorted(agents) + [HERE / "CONTRACT.md"] + sorted(p for p in APPS.rglob("*") if p.is_file())
    for file in files:
        if "__pycache__" not in file.parts and file.name != ".DS_Store":
            digest.update(str(file.relative_to(HERE)).encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def check_frozen():
    """All results must come from the same instructions and the same apps."""
    file, now = RESULTS / "frozen.txt", fingerprint()
    if file.exists() and file.read_text().strip() != now:
        raise Stop(
            "The agent instructions, the task or the apps changed after the first run, so old and new results "
            f"cannot be mixed. Move {RESULTS} away and run everything again."
        )
    RESULTS.mkdir(parents=True, exist_ok=True)
    file.write_text(now + "\n")


# ---------- Scoring: plain code, with the referee ----------

scores = {}
scores_lock = threading.Lock()


def score_test(app, file):
    """What one test proves. The same test is judged only once."""
    key = (app, file.read_bytes())
    with scores_lock:
        if key in scores:
            return scores[key]
    buggy = referee.judge(APPS / app, file)
    score = {"buggy": buggy.result, "found": [], "kind": "false alarm", "detail": buggy.detail[-1500:]}
    if buggy.result == "fail":
        count = len(json.loads((ANSWERS / app / "bugs.json").read_text()))
        versions = [ANSWERS / app / f"only_bug_{n}_fixed" for n in range(1, count + 1)]
        with ThreadPoolExecutor(3) as pool:
            clean, *fixed = pool.map(lambda site: referee.judge(site, file).result, [ANSWERS / app / "clean", *versions])
        score["clean"] = clean
        score["only_fixed"] = fixed
        if clean == "pass":
            score["found"] = [n for n, result in enumerate(fixed, 1) if result == "pass"]
        score["kind"] = "found" if score["found"] else "needs review"
    with scores_lock:
        scores[key] = score
    return score


def score_run(entry):
    folder = run_folder(entry["app"], entry["repeat"], entry["slot"])
    for finding in entry["findings"]:
        if "kind" not in finding:
            finding.update(score_test(entry["app"], folder / "tests" / finding["file"]))
    entry["scored"] = True
    save(entry)


# ---------- Running agents ----------


def set_model(folder, agent, model):
    file = folder / ".claude/agents" / f"{agent}.md"
    text, changed = re.subn(r"(?m)^model: .*$", f"model: {model}", file.read_text(), count=1)
    if changed != 1:
        raise Stop(f"{agent}.md has no model line")
    file.write_text(text)


def play(ask, app, repeat, slot, stopped=()):
    """One agent run, saved as soon as it ends."""
    agent, model = SLOTS[slot]
    earlier = load(app, repeat, slot) or {}
    with tempfile.TemporaryDirectory(prefix="hvb-agent-") as name:
        folder = Path(name).resolve()
        prepare_folder(folder, APPS / app, agent)
        set_model(folder, agent, model)
        prompt = attack_prompt((APPS / app / "IDEA.md").read_text().strip(), MAX_FINDINGS)
        answer = ask(agent, prompt, folder, app, slot)
        if answer["stop"]:
            raise Stop(answer["stop"])
        if stopped and not answer["ok"]:  # ended by our own stop, so this is not a result
            raise Stop(stopped[0])
        files = sorted(folder.glob("new_tests/test_*.py"), key=lambda p: (len(p.name), p.name))
        tests = [p.read_text(errors="replace") for p in files if p.is_file() and not p.is_symlink()]
    status = "finished" if answer["ok"] else "timed out" if answer.get("timed_out") else "failed"
    entry = {"app": app, "repeat": repeat, "slot": slot, "agent": agent, "model": model, "status": status}
    entry.update({k: v for k, v in answer.items() if k not in ("agent", "ok", "stop")})
    entry["failures"] = earlier.get("failures", [])
    entry["findings"] = []
    if status == "failed":  # a technical problem: the next start tries again
        entry["failures"] = entry["failures"] + [answer.get("summary", "")[:500]]
        tests = []
    target = run_folder(app, repeat, slot) / "tests"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    entry["reported"] = len(tests)
    for number, code in enumerate(tests[:MAX_FINDINGS], 1):
        (target / f"test_{number}.py").write_text(code)
        entry["findings"].append({"file": f"test_{number}.py", "title": title_of(code)})
    save(entry)
    return entry


def slots_of(setups):
    """The slots these setups need, each one once."""
    return [slot for slot in SLOTS if any(slot in SETUPS[name] for name in setups)]


def run_missing(ask, apps, repeats, workers=WORKERS, setups=tuple(SETUPS)):
    """Run everything that has no result yet. Returns how many runs are left."""
    jobs = [(app, repeat, slot) for repeat in repeats for app in apps for slot in slots_of(setups)]
    missing = [job for job in jobs if not is_done(load(*job))]
    print(f"{len(jobs) - len(missing)} of {len(jobs)} runs are done, {len(missing)} to go", flush=True)
    stopped = []

    def work(job):
        if stopped:
            return
        try:
            entry = play(ask, *job, stopped)
        except Stop as problem:
            stopped.append(str(problem))
            return
        if entry["status"] != "failed":
            score_run(entry)
        found = sorted({n for f in entry["findings"] for n in f.get("found", [])})
        print(f"{' '.join(map(str, job)):32} {entry['status']}, {len(entry['findings'])} findings, "
              f"{len(found)} hidden bugs, {entry.get('seconds', 0)} s", flush=True)  # fmt: skip

    with ThreadPoolExecutor(workers) as pool:
        try:
            for result in [pool.submit(work, job) for job in missing]:
                result.result()
        except BaseException:
            stopped.append("interrupted")
            stop_agents()
            raise
    for job in jobs:  # runs that were saved but not scored before a stop
        entry = load(*job)
        if is_done(entry) and not entry.get("scored"):
            score_run(entry)
    left = sum(not is_done(load(*job)) for job in jobs)
    if stopped:
        raise Stop(f"{stopped[0]}\n{left} of {len(jobs)} runs are left. The same command continues with them.")
    return left


# ---------- Stand-in agents ----------


def stand_in(agent, prompt, folder, app, slot):
    """Writes known tests instead of thinking. Shows that the machinery works, nothing else."""
    bugs = json.loads((ANSWERS / app / "bugs.json").read_text())
    answers = {b["number"]: (ANSWERS / app / "tests" / f"test_bug_{b['number']}.py").read_text() for b in bugs}
    kinds = {"access-hacker": "access", "input-hacker": "input", "logic-hacker": "business", "bug-finder": "ordinary"}
    if agent in kinds:
        tests = [answers[b["number"]] for b in bugs if b["type"] == kinds[agent]]
    else:
        tests = [answers[1], answers[2], answers[2], "def test_x():\n    raise ValueError('broken')\n"]
    for number, code in enumerate(tests, 1):
        (folder / "new_tests" / f"test_{number}.py").write_text(code)
    return {"agent": agent, "ok": True, "stop": None, "summary": "stand-in", "seconds": 1, "output_tokens": 100}


# ---------- Report ----------


def setup_result(slots, apps, repeat):
    """One setup in one repeat, or None if a run is missing."""
    entries = [load(app, repeat, slot) for app in apps for slot in slots]
    if not all(is_done(e) and e.get("scored") for e in entries):
        return None
    findings = [(e, f) for e in entries for f in e["findings"]]
    return {
        "found": sorted({f"{e['app']}-{n}" for e, f in findings for n in f["found"]}),
        "false_alarms": sum(f["kind"] == "false alarm" for _, f in findings),
        "review": sum(f["kind"] == "needs review" for _, f in findings),
        "seconds": sum(e.get("seconds") or 0 for e in entries),
        "output_tokens": sum(e.get("output_tokens") or 0 for e in entries),
        "cost_usd": round(sum(e.get("cost_usd") or 0 for e in entries), 4),
    }


def summarize(apps, repeats, names=tuple(SETUPS)):
    bugs = {}
    for app in apps:
        for bug in json.loads((ANSWERS / app / "bugs.json").read_text()):
            bugs[f"{app}-{bug['number']}"] = bug
    setups = {
        name: {r: result for r in repeats if (result := setup_result(SETUPS[name], apps, r))} for name in names
    }
    runs = [e for app in apps for r in repeats for slot in slots_of(names) if (e := load(app, r, slot))]
    return {"apps": apps, "bugs": bugs, "setups": setups, "runs": runs}


def average(values):
    return sum(values) / len(values)


def print_table(heads, rows):
    rows = [[str(cell) for cell in row] for row in [heads, *rows]]
    widths = [max(len(row[i]) for row in rows) for i in range(len(heads))]
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())
    print()


def report(apps, repeats, names=tuple(SETUPS)):
    data = summarize(apps, repeats, names)
    bugs, setups = data["bugs"], data["setups"]
    print(f"\nBugs found of {len(bugs)}. Averages over the complete repeats.\n")
    rows = []
    for name, results in setups.items():
        if not results:
            rows.append([name, 0, "-", "-", "-", "-", "-", "-"])
            continue
        numbers = [len(r["found"]) for r in results.values()]
        mean = lambda key: average([r[key] for r in results.values()])
        rows.append([name, len(results), f"{average(numbers):.1f}", f"{min(numbers)} to {max(numbers)}",
                     f"{mean('false_alarms'):.1f}", f"{mean('review'):.1f}", f"{mean('seconds'):.0f}",
                     f"{mean('output_tokens'):.0f}"])  # fmt: skip
    print_table(["Setup", "Repeats", "Found", "Range", "False alarms", "For review", "Seconds", "Output tokens"], rows)
    groups = [("type", t) for t in ("access", "business", "input", "ordinary")]
    groups += [("difficulty", d) for d in ("easy", "medium", "hard")]
    rows = []
    for key, value in groups:
        members = {i for i, bug in bugs.items() if bug[key] == value}
        cells = [f"{average([len(members & set(r['found'])) for r in results.values()]):.1f}" if results else "-"
                 for results in setups.values()]  # fmt: skip
        rows.append([value, len(members), *cells])
    print_table(["Kind", "Hidden", *setups], rows)
    seen = {i for results in setups.values() for r in results.values() for i in r["found"]}
    if any(setups.values()):
        for i in sorted(set(bugs) - seen):
            print(f"Not found by any setup shown: {i} {bugs[i]['title']}")
    for entry in data["runs"]:
        where = f"{entry['app']} repeat {entry['repeat']} {entry['slot']}"
        for finding in entry["findings"]:
            if finding.get("kind") == "needs review":
                print(f"Needs review: {where} {finding['file']}: {finding['title']} (clean app: {finding['clean']})")
        if entry["failures"]:
            print(f"Technical failures: {where}: {len(entry['failures'])}")
    if RESULTS.exists():
        (RESULTS / "summary.json").write_text(json.dumps({k: data[k] for k in ("apps", "bugs", "setups")}, indent=2))
    return data


def main():
    global RESULTS
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--dry-run", action="store_true", help="use stand-in agents and no Claude usage")
    what.add_argument("--report", action="store_true", help="only show the results so far")
    parser.add_argument("--apps", help="a part of the apps, like gym,food")
    parser.add_argument("--repeats", type=int, default=REPEATS, help="how many repeats, counted from the first")
    parser.add_argument("--setups", default=",".join(SETUPS), help=f"a part of the setups: {', '.join(SETUPS)}")
    parser.add_argument("--hard", action="store_true", help="the large app with 12 bugs")
    options = parser.parse_args()
    if options.hard:
        use_hard_test()
    apps, repeats = options.apps.split(",") if options.apps else APP_NAMES, range(1, options.repeats + 1)
    if not set(apps) <= set(APP_NAMES) or options.repeats < 1:
        parser.error(f"choose apps from {', '.join(APP_NAMES)} and at least 1 repeat")
    known = {name.lower(): name for name in SETUPS}
    wanted = {name.strip().lower() for name in options.setups.split(",")}
    if not wanted <= set(known):
        parser.error(f"choose setups from {', '.join(SETUPS)}")
    setups = [name for name in SETUPS if name.lower() in wanted]
    if options.report:
        report(apps, repeats, setups)
        return 0
    try:
        referee.prepare()
        if options.dry_run:
            print("DRY RUN: stand-in agents. These numbers say nothing about real agents.")
            with tempfile.TemporaryDirectory(prefix="hvb-dry-") as folder:
                RESULTS = Path(folder)
                run_missing(stand_in, apps, repeats, setups=setups)
                report(apps, repeats, setups)
            return 0
        claude = find_claude()
        check_claude(claude)
        check_frozen()
        ask = lambda agent, prompt, folder, app, slot: call_agent(claude, agent, prompt, folder, MINUTES)
        left = run_missing(ask, apps, repeats, setups=setups)
    except (Stop, referee.DockerProblem) as problem:
        print(f"Stopped: {problem}")
        return 1
    except KeyboardInterrupt:
        print("Stopped by you. The same command continues with the missing runs.")
        return 1
    report(apps, repeats, setups)
    if left:
        print(f"{left} runs failed for technical reasons. The same command tries them again.")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
