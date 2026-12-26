"""The design check: plain code takes the pictures and counts the points. The design judge only looks and explains.

    python design.py SITE_FOLDER [FOLDER_FOR_THE_PICTURES]

This command only takes the pictures. No AI is asked.
"""
import json
import shutil
import sys
from pathlib import Path

import browser
from referee import DockerProblem

NAME = "design-judge"
CHECKS = {
    "first_look": "Within 3 seconds a new visitor knows what this is and what to do first.",
    "character": "Colours, type and shapes belong to this subject and would look wrong on another site. It does not look generated.",
    "layout": "The desktop page uses its width, has a clear order, and things line up. Nothing is crowded, lost or strangely empty.",
    "phone": "The phone has its own arrangement. Nothing is cut off or too small to tap, and the page does not scroll sideways.",
    "type": "Text is easy to read, headings and body are clearly different, and no text is clipped or covered.",
    "colour": "Contrast is strong, and colour has a job: the most important action stands out, and only that.",
    "pictures": "Pictures are different, made with care and show the thing itself. A site that needs none scores for how it shows its information.",
    "consistency": "All views belong to one product: the same buttons, spacing, corners and icons everywhere.",
    "content": "The page looks alive and believable: real words, enough entries, no filler. Empty places say what to do next.",
    "tasks": "Forms, login, the main task and the work areas are clear: labels, next step, errors and success next to where they happen.",
}
PASS = 80  # of 100
WOBBLE = 5  # points by which two looks at the same site can differ
RETURNS = 2  # how often a site goes back to the Builder, because each time costs a lot of the Claude plan


def take_pictures(site, target):
    """Picture the site's views on a fresh copy. Returns the views and what went wrong on the way."""
    files = {name: (browser.FILES / name).read_bytes() for name in ("browser_fixtures.py", "pictures.py")}
    code, output, made = browser.run_sealed(site, files, ["pictures.py"], 120)
    try:
        views = json.loads(made["views.json"])
    except (KeyError, ValueError):
        return [], output[-1500:]
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for view in views:
        (target / view["picture"]).write_bytes(made[view["picture"]])
    notes = [line for line in output.splitlines() if line.startswith(("No picture of ", "Script error on "))]
    return views, "\n".join(notes)[:1500]


def list_views(views):
    return "\n".join(
        f"- pictures/{v['picture']}: {v['address']}"
        + (f" (measured: {v['too_wide']} pixels wider than the screen, so it scrolls sideways)" if v["too_wide"] else "")
        for v in views
    )


def prompt(idea, needs, views, problems, before):
    text = (
        f"The site was built from this idea: {idea}\n\n"
        + (f"It promises to do all of this:\n{needs}\n\n" if needs else "")
        + f"Plain code took these pictures as a visitor without login:\n{list_views(views)}\n\n"
        + "Two things come from the way they were taken and are not faults: in a long picture, a bar that is fixed to the bottom "
        "of the screen appears in the middle, over the content. And this browser has only a few fonts, so a page may show its "
        "second choice.\n\n"
        + (f"It also noted:\n{problems}\n\n" if problems.strip() else "")
        + "Give 0, 1 or 2 points for each check:\n"
        + "\n".join(f"- {name}: {what}" for name, what in CHECKS.items())
        + "\n\nWrite design.json, like this, with all "
        + f"{len(CHECKS)} checks:\n"
        '{"checks": [{"check": "first_look", "points": 1, "why": "what you see, and in which picture or view"}], '
        '"fix": ["one concrete change, the most important first"]}\n'
        "List at most 8 changes. Each one says where it is, what is wrong and what would be right."
    )
    if before:
        text += "\n\nYou asked for these changes last time. Look whether they were really made:\n" + "\n".join(f"- {f}" for f in before)
    return text


def read_review(path):
    """The judge's points, or None if they are incomplete. The score is counted here, not by the judge."""
    try:
        answer = json.loads(path.read_text())
        given = {c["check"]: c for c in answer["checks"]}
        checks = []
        for name in CHECKS:
            points = given[name]["points"]
            if type(points) is not int or points not in (0, 1, 2):
                return None
            checks.append({"check": name, "points": points, "why": str(given[name].get("why", ""))[:600]})
        fix = [str(f)[:600] for f in answer.get("fix") or []][:8]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    score = sum(c["points"] for c in checks) * 100 // (2 * len(CHECKS))
    return {"score": score, "passed": score >= PASS and all(c["points"] for c in checks), "checks": checks, "fix": fix}


def complaints(review):
    weak = [c for c in review["checks"] if c["points"] < 2]
    return (
        f"Score: {review['score']} of 100. It needs {PASS}, and no check may have 0 points.\n\nWhat is weak:\n"
        + "\n".join(f"- {c['check']} ({c['points']} of 2): {c['why']}" for c in weak)
        + "\n\nWhat to change, the most important first:\n"
        + "\n".join(f"- {f}" for f in review["fix"])
    )


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    folder = Path(sys.argv[2] if len(sys.argv) == 3 else "pictures")
    if folder.exists():
        sys.exit(f"{folder} exists already. Name a new folder.")
    try:
        found, notes = take_pictures(Path(sys.argv[1]), folder)
    except (DockerProblem, OSError) as problem:
        sys.exit(str(problem))
    print(list_views(found).replace("pictures/", f"{folder}/"))
    print(notes)
