"""Score runs on the print shop with the answer key: python check_prints.py sites/SITE_FOLDER [...]

run.py never uses the answer key. A reported problem counts as planted bug N if its test fails on the shop with all 6
bugs, passes on the clean shop and passes on the shop where only bug N is repaired. This is the referee's work alone,
so a wrong verdict of the judge cannot hide a bug that was found.
"""
import json
import sys
import tempfile
from pathlib import Path

import referee

HERE = Path(__file__).resolve().parent
KEY, SHOP = HERE / "answer_key/prints", HERE / "print_shop"


def answers():
    sys.path.insert(0, str(KEY))
    import print_bugs

    return print_bugs


def score(site, planted=True):
    """For a run on the clean shop, planted is False: nothing can be found there, and no wrong report is excused."""
    key = answers()
    state = json.loads((site / "results.json").read_text())
    findings = state["findings"]
    tests = [site / "bugs" / f["file"] for f in findings]
    found = {number: [] for number in key.BUGS}
    with tempfile.TemporaryDirectory(prefix="hvb-prints-") as folder:
        on_buggy, on_clean = referee.judge_many(SHOP / "buggy", tests), referee.judge_many(SHOP / "clean", tests)
        for number in key.BUGS if planted else ():
            only_fixed = Path(folder) / str(number)
            key.write_version(only_fixed, [n for n in key.BUGS if n != number])
            for f, a, b, c in zip(findings, on_buggy, on_clean, referee.judge_many(only_fixed, tests)):
                if (a.result, b.result, c.result) == ("fail", "pass", "pass"):
                    found[number].append(f["id"])
    matched = {name for names in found.values() for name in names}
    others = [f for f in findings if f["id"] not in matched]
    after = referee.judge_many(site, [KEY / "tests" / f"test_print_bug_{number}.py" for number in key.BUGS])
    features = referee.judge_many(site, referee.feature_tests(SHOP / "clean"))
    show = lambda f: f"{f['id']}: {f['title']} [{f['status']}, {f.get('referee', 'not tested')}] {f['reason']}"
    clean = {f["id"]: result.result for f, result in zip(findings, on_clean)}
    return {
        "site": site.name,
        "status": state["status"],
        "found": [number for number, names in found.items() if names],
        "missed": [f"{number}: {key.BUGS[number]['title']}" for number, names in found.items() if planted and not names],
        "found_by": found,
        "reported": len(findings),
        "false_alarms": [show(f) for f in others if f["status"] == "false_alarm"],
        "other_accepted": [f"{show(f)} (clean shop: {clean[f['id']]})" for f in others if f["status"] != "false_alarm"],
        "answer_tests_now": {number: result.result for number, result in zip(key.BUGS, after)},
        "features_broken": [r.file for r in features if r.result != "pass"],
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(json.dumps([score(Path(folder).resolve()) for folder in sys.argv[1:]], indent=2, ensure_ascii=False))
