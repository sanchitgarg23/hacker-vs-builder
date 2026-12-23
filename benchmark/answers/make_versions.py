"""Makes the buggy apps and the scoring versions from the clean apps and bugs.py.

    python benchmark/answers/make_versions.py
"""
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

ANSWERS = Path(__file__).resolve().parent
sys.path[:0] = [str(ANSWERS), str(ANSWERS.parent.parent)]

import referee  # noqa: E402
from bugs import BUGS  # noqa: E402

APPS = ANSWERS.parent / "apps"


def write_version(clean, target, bugs):
    """A copy of the clean app with these bugs in it."""
    shutil.rmtree(target, ignore_errors=True)
    referee.copy_app(clean, target)
    for bug in bugs:
        for name, before, after in bug["edits"]:
            file = target / name
            code = file.read_text()
            if code.count(before) != 1:
                raise SystemExit(f"{name}: the text for '{bug['title']}' is there {code.count(before)} times")
            file.write_text(code.replace(before, after))


def main():
    kinds, levels, wide = Counter(), Counter(), 0
    for app, bugs in BUGS.items():
        answers, clean = ANSWERS / app, ANSWERS / app / "clean"
        write_version(clean / "app", APPS / app / "app", bugs)
        shutil.rmtree(APPS / app / "tests", ignore_errors=True)
        shutil.copytree(clean / "tests", APPS / app / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(clean / "IDEA.md", APPS / app / "IDEA.md")
        for number in range(1, len(bugs) + 1):
            others = [bug for n, bug in enumerate(bugs, 1) if n != number]
            write_version(clean / "app", answers / f"only_bug_{number}_fixed" / "app", others)
        listing = [{"number": n, **{k: v for k, v in bug.items() if k != "edits"}} for n, bug in enumerate(bugs, 1)]
        (answers / "bugs.json").write_text(json.dumps(listing, indent=2) + "\n")
        kinds.update(bug["type"] for bug in bugs)
        levels.update(bug["difficulty"] for bug in bugs)
        wide += sum(len(bug["files"]) > 1 for bug in bugs)
    print(dict(kinds), dict(levels), f"{wide} need two or more files")


if __name__ == "__main__":
    main()
