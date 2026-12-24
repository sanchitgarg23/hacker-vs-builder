"""Makes the buggy market app and the scoring versions from the clean app and bugs.py.

    python benchmark/hard/answers/make_versions.py
"""
import importlib.util
import json
import shutil
from pathlib import Path

ANSWERS = Path(__file__).resolve().parent
ROOT = ANSWERS.parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    hard = load("hard_bugs", ANSWERS / "bugs.py")
    write_version = load("first_versions", ROOT / "benchmark/answers/make_versions.py").write_version
    for app, bugs in hard.BUGS.items():
        answers, target = ANSWERS / app, ANSWERS.parent / "apps" / app
        clean = answers / "clean"
        write_version(clean / "app", target / "app", bugs)
        shutil.rmtree(target / "tests", ignore_errors=True)
        shutil.copytree(clean / "tests", target / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(clean / "IDEA.md", target / "IDEA.md")
        for number in range(1, len(bugs) + 1):
            others = [bug for n, bug in enumerate(bugs, 1) if n != number]
            write_version(clean / "app", answers / f"only_bug_{number}_fixed" / "app", others)
        listing = [{"number": n, **{k: v for k, v in bug.items() if k != "edits"}} for n, bug in enumerate(bugs, 1)]
        (answers / "bugs.json").write_text(json.dumps(listing, indent=2) + "\n")
        (answers / "decoys.json").write_text(json.dumps(hard.DECOYS[app], indent=2) + "\n")
        print(f"{app}: {len(bugs)} bugs, {len(hard.DECOYS[app])} decoys")


if __name__ == "__main__":
    main()
