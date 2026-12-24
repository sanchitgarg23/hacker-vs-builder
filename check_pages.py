"""Score runs on the store with page bugs with the answer key: python check_pages.py sites/SITE_FOLDER [...]

run.py never uses the answer key. A finding counts as planted bug N if its test fails on the store with all 3 bugs,
passes on the clean store and passes on the store where only bug N is repaired.
"""
import json
import sys
import tempfile
from pathlib import Path

import browser
import referee

HERE = Path(__file__).resolve().parent
KEY = HERE / "answer_key/pages"
sys.path.insert(0, str(KEY))
from bugs import BUGGY, BUGS, CLEAN, write_version  # noqa: E402


def score(site):
    state = json.loads((site / "results.json").read_text())
    findings = state["findings"]
    accepted = [f for f in findings if f["status"] in ("open", "fixed", "duplicate")]
    tests = [site / "bugs" / f["file"] for f in accepted]
    planted = {number: [] for number in BUGS}
    with tempfile.TemporaryDirectory(prefix="hvb-pages-") as folder:
        on_buggy, on_clean = browser.judge_many(BUGGY, tests), browser.judge_many(CLEAN, tests)
        for number in BUGS:
            only_fixed = Path(folder) / str(number)
            write_version(only_fixed, [n for n in BUGS if n != number])
            for f, a, b, c in zip(accepted, on_buggy, on_clean, browser.judge_many(only_fixed, tests)):
                if (a.result, b.result, c.result) == ("fail", "pass", "pass"):
                    planted[number].append(f["id"])
    answers = browser.judge_many(site, [KEY / "tests" / f"test_page_bug_{number}.py" for number in BUGS])
    features = referee.judge_many(site, referee.feature_tests(CLEAN))
    matched = {name for names in planted.values() for name in names}
    return {
        "site": site.name,
        "status": state["status"],
        "planted_bugs": {
            number: {"kind": bug["kind"], "title": bug["title"], "found_by": planted[number], "answer_test": answer.result}
            for (number, bug), answer in zip(BUGS.items(), answers)
        },
        "reported": len(findings),
        "false_alarms": [f"{f['title']} [{f.get('referee', 'not tested')}] {f['reason']}" for f in findings if f["status"] == "false_alarm"],
        "other_accepted": [f"{f['title']} [{f['status']}]" for f in accepted if f["id"] not in matched],
        "features_broken": [r.file for r in features if r.result != "pass"],
    }  # fmt: skip


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(json.dumps([score(Path(folder).resolve()) for folder in sys.argv[1:]], indent=2, ensure_ascii=False))
