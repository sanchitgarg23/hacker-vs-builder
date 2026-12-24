"""The old hunter against the new one (hunter-v5) on the print shop, one run each.

    python compare_hunters.py --freeze       write the fingerprint, before the first run
    python compare_hunters.py old-buggy      one run: old-buggy, new-buggy or new-clean
    python compare_hunters.py --report       score the runs and apply the rule in DECISIONS.md

A run is one round of run.py without the repairs: the hunter, the referee and the judge. Both hunters get the same
task, model, limits and judge. Only the hunter's instructions differ.
"""
import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime

import referee
from run import HERE, MAX_FINDINGS, MINUTES, SITES, Run, Stop, attack_prompt, check_claude, find_claude

RUNS = {"old-buggy": ("hunter", "buggy"), "new-buggy": ("hunter-v5", "buggy"), "new-clean": ("hunter-v5", "clean")}
SHOP, KEY, SAVED = HERE / "print_shop", HERE / "answer_key/prints", HERE / "evidence/v5"
FROZEN = SAVED / "frozen.txt"


def fingerprint():
    """Changes when anything changes that could change a result or a score."""
    limits = [[MINUTES[agent], MAX_FINDINGS[agent]] for agent in ("hunter", "hunter-v5")]
    digest = hashlib.sha256(json.dumps([RUNS, limits, attack_prompt("", 15)]).encode())
    files = [HERE / ".claude/agents" / f"{name}.md" for name in ("hunter", "hunter-v5", "judge")]
    files += [HERE / name for name in ("CONTRACT.md", "check_prints.py", "compare_hunters.py", "referee.py")]
    files += sorted(p for folder in (SHOP, KEY, HERE / "referee_files") for p in folder.rglob("*") if p.is_file())
    for file in files:
        if "__pycache__" not in file.parts and file.name != ".DS_Store":
            digest.update(str(file.relative_to(HERE)).encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def play(name):
    """One run. A finished run is never replaced."""
    agent, store = RUNS[name]
    if not FROZEN.exists() or FROZEN.read_text().strip() != fingerprint():
        raise Stop("Something changed after the freeze, or nothing is frozen yet.")
    site = SITES / f"v5-{name}"
    if site.exists():
        raise Stop(f"{site} exists already. Each run happens once. Move it away only after a technical failure.")
    referee.prepare()
    claude = find_claude()
    check_claude(claude)
    site.mkdir(parents=True)
    referee.copy_app(SHOP / store / "app", site / "app")
    shutil.copytree(SHOP / store / "tests", site / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    state = {"idea": (SHOP / store / "IDEA.md").read_text().strip(), "demo": True, "status": "running", "message": "",
             "now": "", "started": datetime.now().isoformat(timespec="seconds"), "built": True, "round": 1,
             "features": {}, "findings": [], "repairs": [], "agents": []}  # fmt: skip
    run = Run(site, state, claude, [agent])
    try:
        run.check_features()
        run.attack()
        run.prove()
        run.decide()
        state["status"] = "finished"
    except (Stop, referee.DockerProblem) as problem:
        state["status"], state["message"] = "stopped", str(problem)
    run.say(f"{name}: {state['status']} {state['message']}")
    return state["status"] == "finished"


def decide(old, new, clean):
    """The rule in DECISIONS.md, as plain code."""
    more_bugs = len(new["found"]) >= len(old["found"]) + 1
    false_alarms = len(new["false_alarms"]) + len(clean["false_alarms"])
    return more_bugs and false_alarms <= len(old["false_alarms"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("name", nargs="?", choices=RUNS)
    what.add_argument("--freeze", action="store_true")
    what.add_argument("--report", action="store_true")
    options = parser.parse_args()
    if options.freeze:
        if FROZEN.exists():
            sys.exit("It is frozen already.")
        FROZEN.write_text(fingerprint() + "\n")
        print("Frozen:", fingerprint())
        return 0
    if options.report:
        from check_prints import score

        scores = {name: score(SITES / f"v5-{name}", planted=store == "buggy") for name, (_, store) in RUNS.items()}
        better = decide(*scores.values())
        print(json.dumps(scores, indent=2, ensure_ascii=False))
        print("\nDecision:", "the new instructions become the default" if better else "the old instructions stay")
        return 0
    try:
        return 0 if play(options.name) else 1
    except (Stop, referee.DockerProblem) as problem:
        sys.exit(f"Stopped: {problem}")


if __name__ == "__main__":
    sys.exit(main())
