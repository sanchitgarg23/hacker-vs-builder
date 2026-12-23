"""Score demo runs with the answer key: python check_answer.py sites/DEMO_FOLDER [...]

run.py never uses the answer key. A finding counts as the planted bug if its test fails on the
original store and passes on the copy where only the planted bug was repaired.
"""
import json
import sys
from pathlib import Path

import referee

HERE = Path(__file__).resolve().parent
DEMO, KEY = HERE / "demo_store", HERE / "answer_key"


def score(site):
    state = json.loads((site / "results.json").read_text())
    accepted = [f for f in state["findings"] if f["status"] in ("open", "fixed", "duplicate")]
    tests = [site / "bugs" / f["file"] for f in accepted]
    original = referee.judge_many(DEMO, tests)
    repaired = referee.judge_many(KEY / "fixed_store", tests)
    planted = [f["id"] for f, a, b in zip(accepted, original, repaired) if (a.result, b.result) == ("fail", "pass")]
    answer = referee.judge(site, KEY / "test_answer.py")
    features = referee.judge_many(site, referee.feature_tests(DEMO))
    others = [f for f in accepted if f["id"] not in planted and f["status"] != "duplicate"]
    return {
        "site": site.name,
        "status": state["status"],
        "planted_found": bool(planted),
        "planted_findings": planted,
        "answer_test": answer.result,
        "false_alarms": sum(f["status"] == "false_alarm" for f in state["findings"]),
        "other_real_bugs": [f"{f['title']} [{f['status']}]" for f in others],
        "features_broken": [r.file for r in features if r.result != "pass"],
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(json.dumps([score(Path(folder).resolve()) for folder in sys.argv[1:]], indent=2))
