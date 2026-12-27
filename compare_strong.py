"""The normal hunter against the stronger one (hunter-v6), on two small shops with hidden mistakes.

    python compare_strong.py --check     does every hidden mistake show, and only where it was put? No Claude usage
    python compare_strong.py --freeze    write the fingerprint, before the first run
    python compare_strong.py --play      do the runs that are missing, two at a time
    python compare_strong.py --report    score the runs and apply the rule in DECISIONS.md

A run is one search by one hunter, without repairs. Both hunters get the same task, model and limits, and neither gets the
owner's permanent checks. The stronger hunter also gets SAME_MOMENT.md, because that fixture is a part of it.

A report counts as hidden mistake N if its test passes on the clean shop and fails on the clean shop with only mistake N.
That is the referee's work alone. A test that fails on the clean shop is a false alarm, unless the judge finds that the
clean shop is really wrong there. The judge sees these reports mixed, without the hunter's name.
"""
import argparse
import hashlib
import json
import random
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import referee
import run
from run import HERE, MAX_FINDINGS, MINUTES, Run, Stop, attack_prompt, check_claude, find_claude

sys.path.insert(0, str(HERE / "answer_key/shed"))
import shed_bugs  # noqa: E402

NORMAL, STRONG = "hunter", "hunter-v6"
RUNS = {f"{shop}-{version}-{agent}-{number}": (agent, shop, version)
        for shop, version, times in (("shed", "buggy", 2), ("shed", "clean", 1), ("stall", "buggy", 1))
        for number in range(1, times + 1) for agent in (NORMAL, STRONG)}  # fmt: skip
KEY, SAVED = HERE / "answer_key/shed", HERE / "evidence/strong"
FROZEN, FOLDERS = SAVED / "frozen.txt", run.SITES / "strong-comparison"
MORE_NEEDED = 2


def fingerprint():
    """Changes when anything changes that could change a result or a score."""
    limits = [[MINUTES[agent], MAX_FINDINGS[agent]] for agent in (NORMAL, STRONG)]
    digest = hashlib.sha256(json.dumps([list(RUNS), limits, attack_prompt("", 15)]).encode())
    files = [HERE / ".claude/agents" / f"{name}.md" for name in (NORMAL, STRONG, "judge")]
    files += [HERE / name for name in ("CONTRACT.md", "compare_strong.py", "referee.py", "run.py")]
    folders = [HERE / name for name in ("tool_shed", "second_stall", "attack_files", "referee_files")] + [KEY]
    files += sorted(p for folder in folders for p in folder.rglob("*") if p.is_file())
    for file in files:
        if "__pycache__" not in file.parts and file.name != ".DS_Store":
            digest.update(str(file.relative_to(HERE)).encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def results(place, tests):
    return run.steady(lambda some: referee.judge_many(place, some), tests)


def with_helper(tests, folder):
    """Copies of the answer tests that carry the fixture for the same moment."""
    copies = []
    for test in tests:
        copies.append(Path(folder) / test.name)
        copies[-1].write_text(run.with_fixture(test.read_text()))
    return copies


def matrix(shop, tests):
    """The result of each test on the clean shop, on the shop as the hunters saw it, and with each single mistake."""
    place, bugs = shed_bugs.SHOPS[shop]
    table = {"clean": results(place / "clean", tests), "buggy": results(place / "buggy", tests)}
    with tempfile.TemporaryDirectory(prefix="hvb-shed-") as name:
        for number in bugs:
            shed_bugs.write_version(shop, [number], Path(name).resolve() / str(number))
            table[number] = results(Path(name).resolve() / str(number), tests)
    return table


def saved_matrix(shop, tests):
    """The same, but kept, so that a stop does not lose it."""
    file = FOLDERS / f"scores-{shop}.json"
    if not file.is_file():
        file.write_text(json.dumps({str(version): [[r.file, r.result, r.detail] for r in done] for version, done in matrix(shop, tests).items()}))
    kept = json.loads(file.read_text())
    if any([row[0] for row in done] != [test.name for test in tests] for done in kept.values()):
        raise Stop(f"{file} belongs to other runs. Move it away.")
    return {int(version) if version.isdigit() else version: [referee.Result(*row) for row in done] for version, done in kept.items()}


def check():
    """Every answer test must fail with its own mistake and on the shop with all of them, and pass everywhere else."""
    right = True
    for shop, (place, bugs) in shed_bugs.SHOPS.items():
        with tempfile.TemporaryDirectory(prefix="hvb-answers-") as folder:
            tests = with_helper([KEY / "tests" / f"test_{shop}_bug_{number}.py" for number in bugs], Path(folder).resolve())
            table = matrix(shop, tests)
        for at, number in enumerate(bugs):
            fails = [version for version, done in table.items() if done[at].result == "fail"]
            others = [version for version, done in table.items() if done[at].result not in ("fail", "pass")]
            good = fails == ["buggy", number] and not others
            right = right and good
            print("ok  " if good else "BAD ", shop, number, bugs[number][0], "" if good else f"fails on {fails}, unclear on {others}")
        for version in ("clean", "buggy"):
            done = referee.judge_many(place / version, referee.feature_tests(place / "buggy"))
            right = right and all(r.result == "pass" for r in done)
            print("feature tests,", shop, version, [r.result for r in done])
    return right


def play(name, claude):
    """One run. A finished run is never replaced."""
    agent, shop, version = RUNS[name]
    site = FOLDERS / name
    if (site / "results.json").is_file():
        return f"{name}: is there already"
    place = shed_bugs.SHOPS[shop][0]
    site.mkdir(parents=True)
    referee.copy_app(place / version / "app", site / "app")
    shutil.copytree(place / "buggy/tests", site / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    state = {**run.fresh_state((place / "IDEA.md").read_text().strip()), "demo": True, "built": True, "round": 1}  # demo: without the owner's checks
    game = Run(site, state, claude, [agent])
    try:
        game.attack()
        state["status"] = "finished"
    except (Stop, referee.DockerProblem) as problem:
        state["status"], state["message"] = "stopped", str(problem)
    game.save()
    if state["status"] != "finished":  # nothing was counted, so this run may happen again
        site.rename(site.with_name(f"failed-{name}-{datetime.now():%H%M%S}"))
        raise Stop(f"{name}: {state['message']}")
    return f"{name}: {len(state['findings'])} reports"


def judge_blind(claude, doubtful):
    """The judge decides about all reports whose test fails on the clean shed, mixed and without the hunter's name."""
    file = SAVED / "judged.json"
    wanted = sorted(doubtful)
    if file.is_file() and (known := json.loads(file.read_text()))["reports"] == wanted:
        return known["verdicts"]
    order = wanted[:]
    random.Random(1).shuffle(order)
    verdicts = {}
    for shop in shed_bugs.SHOPS:
        mine = [name for name in order if RUNS[name.split("/")[0]][1] == shop]
        if not mine:
            continue
        place = shed_bugs.SHOPS[shop][0]
        site = Path(tempfile.mkdtemp(prefix="hvb-judge-")).resolve()
        referee.copy_app(place / "clean/app", site / "app")
        shutil.copytree(place / "buggy/tests", site / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        state = {**run.fresh_state((place / "IDEA.md").read_text().strip()), "demo": True, "built": True, "round": 1}
        game = Run(site, state, claude, [NORMAL])
        for number, name in enumerate(mine, 1):
            code, output = doubtful[name]
            finding = game.add_finding("report", number, code)
            finding.update(status="proven", detail=output)
        game.decide()
        for name, finding in zip(mine, state["findings"]):
            twin = next((f for f in state["findings"] if f["id"] == finding.get("duplicate_of")), finding)
            real = "false_alarm" not in (finding["status"], twin["status"])
            verdicts[name] = {"real": real, "title": finding["title"], "status": finding["status"], "reason": finding["reason"]}
    file.write_text(json.dumps({"reports": wanted, "verdicts": verdicts}, indent=1, ensure_ascii=False))
    return verdicts


def decide(normal, strong):
    """The rule in DECISIONS.md, as plain code."""
    more = strong["found"] >= normal["found"] + MORE_NEEDED
    never_fewer = all(strong["by_shop"][shop] >= normal["by_shop"][shop] for shop in strong["by_shop"])
    return more and never_fewer and strong["false_alarms"] <= normal["false_alarms"]


def report(claude):
    missing = [name for name in RUNS if not (FOLDERS / name / "results.json").is_file()]
    if missing:
        raise Stop("These runs are missing: " + ", ".join(missing))
    runs, doubtful = {}, {}
    for shop, (_, bugs) in shed_bugs.SHOPS.items():
        names = [name for name in RUNS if RUNS[name][1] == shop]
        tests = [(name, f, FOLDERS / name / "bugs" / f["file"]) for name in names for f in json.loads((FOLDERS / name / "results.json").read_text())["findings"]]
        table = saved_matrix(shop, [test for _, _, test in tests])
        for name in names:
            state = json.loads((FOLDERS / name / "results.json").read_text())
            runs[name] = {"reports": len(state["findings"]), "found": [], "other": [], "invalid": [], "doubtful": [], "seconds": state["agents"][0]["seconds"],
                          "cost_usd": state["agents"][0].get("cost_usd"), "models": state["agents"][0].get("models")}  # fmt: skip
        for at, (name, finding, test) in enumerate(tests):
            clean, seen = table["clean"][at].result, table[RUNS[name][2]][at].result
            hit = [n for n in bugs if clean == "pass" and table[n][at].result == "fail"] if RUNS[name][2] == "buggy" else []
            if hit:
                runs[name]["found"] += hit
            elif seen != "fail":
                runs[name]["invalid"].append(f"{finding['title']} [{seen}]")
            elif clean == "fail":
                key = f"{name}/{finding['id']}"
                doubtful[key] = test.read_text(), table["clean"][at].detail
                runs[name]["doubtful"].append(key)
            else:
                runs[name]["other"].append(finding["title"])
    verdicts = judge_blind(claude, doubtful) if doubtful else {}
    totals = {}
    for agent in (NORMAL, STRONG):
        mine = {name: r for name, r in runs.items() if RUNS[name][0] == agent}
        for r in mine.values():
            r["found"] = sorted(set(r["found"]))
        flat = [(name, n) for name, r in mine.items() for n in r["found"]]
        kind = lambda word: sum(shed_bugs.SHOPS[RUNS[name][1]][1][n][1] == word for name, n in flat)
        totals[agent] = {
            "found": len(flat), "of": sum(len(shed_bugs.SHOPS[RUNS[name][1]][1]) for name in mine if RUNS[name][2] == "buggy"),
            "by_shop": {shop: sum(RUNS[name][1] == shop for name, _ in flat) for shop in shed_bugs.SHOPS},
            "people": kind("people"), "ordinary": kind("ordinary"),
            "false_alarms": sum(not verdicts[key]["real"] for r in mine.values() for key in r["doubtful"]),
            "real_unplanned": sum(verdicts[key]["real"] for r in mine.values() for key in r["doubtful"]) + sum(len(r["other"]) for r in mine.values()),
            "proves_nothing": sum(len(r["invalid"]) for r in mine.values()),
        }  # fmt: skip
    better = decide(totals[NORMAL], totals[STRONG])
    return {"runs": runs, "judged_on_clean_shop": verdicts, "totals": totals, "stronger_becomes_default": better}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    for name in ("check", "freeze", "play", "report"):
        what.add_argument("--" + name, action="store_true")
    options = parser.parse_args()
    if options.check:
        return 0 if check() else 1
    SAVED.mkdir(parents=True, exist_ok=True)
    if options.freeze:
        if FROZEN.exists():
            sys.exit("It is frozen already.")
        FROZEN.write_text(fingerprint() + "\n")
        print("Frozen:", fingerprint())
        return 0
    try:
        if not FROZEN.exists() or FROZEN.read_text().strip() != fingerprint():
            raise Stop("Something changed after the freeze, or nothing is frozen yet.")
        referee.prepare()
        claude = find_claude()
        check_claude(claude)
        if options.play:
            with ThreadPoolExecutor(2) as pool:  # one of each hunter at a time
                for line in pool.map(lambda name: play(name, claude), RUNS):
                    print(line, flush=True)
            return 0
        done = report(claude)
        (SAVED / "comparison.json").write_text(json.dumps(done, indent=1, ensure_ascii=False) + "\n")
        print(json.dumps(done, indent=1, ensure_ascii=False))
        return 0
    except (Stop, referee.DockerProblem) as problem:
        sys.exit(f"Stopped: {problem}")


if __name__ == "__main__":
    sys.exit(main())
