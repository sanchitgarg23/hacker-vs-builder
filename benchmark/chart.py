"""Draws benchmark/chart.svg from the saved results: python benchmark/chart.py"""
import json
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
APPS = [(name, HERE / "results", HERE / "answers") for name in ("gym", "food", "tickets", "tasks")]
APPS.append(("market", HERE / "hard/results", HERE / "hard/answers"))
GENERAL = [f"general-{n}" for n in range(1, 5)]
TEAM = ["access-hacker", "input-hacker", "logic-hacker", "bug-finder"]
SETUPS = [
    ("One cheap agent", "Sonnet, 1 run", ["general-cheap"]),
    ("One agent", "Opus, 1 run", ["general-1"]),
    ("Same agent x4", "Opus, 4 runs", GENERAL),
    ("Team", "Opus, 4 specialists", TEAM),
]
SQUARE, STEP, LEFT, TOP, ROW, WIDTH = 13, 15, 170, 112, 58, 800
INK, MUTED, LINE, FOUND = "#191919", "#666666", "#e4e4e4", "#257de0"


def found(results, app, slots):
    """The bugs a setup found in repeat 1, or None if one of its runs does not exist."""
    files = [results / app / "repeat_1" / slot / "run.json" for slot in slots]
    if not all(file.exists() for file in files):
        return None
    return {n for file in files for finding in json.loads(file.read_text())["findings"] for n in finding["found"]}


def text(x, y, words, color=INK, size=13, weight=400):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}">{escape(words)}</text>'


def draw():
    height = TOP + ROW * len(SETUPS) + 44
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
        'role="img" aria-label="Hidden bugs found by each setup on each app" font-family="system-ui, sans-serif">',
        f'<rect width="{WIDTH}" height="{height}" fill="#ffffff"/>',
        text(20, 30, "Every setup found every hidden bug, wherever it ran", size=17, weight=600),
        text(20, 52, "One square is one hidden bug. Blue: found. Each setup tried an app once at most.", MUTED),
    ]
    x = LEFT
    for app, results, answers in APPS:
        bugs = [bug["number"] for bug in json.loads((answers / app / "bugs.json").read_text())]
        parts.append(text(x, TOP - 18, app, weight=600))
        for row, (_, _, slots) in enumerate(SETUPS):
            y = TOP + ROW * row
            hits = found(results, app, slots)
            if hits is None:
                parts.append(text(x, y + 25, "not run", MUTED, 12))
                continue
            for column, bug in enumerate(bugs):
                fill = FOUND if bug in hits else "#ffffff"
                parts.append(f'<rect x="{x + STEP * column + 0.5}" y="{y + 10.5}" width="{SQUARE - 1}" height="{SQUARE - 1}" '
                             f'rx="2" fill="{fill}" stroke="{FOUND}"/>')  # fmt: skip
            parts.append(text(x, y + 40, f"{len(hits)} of {len(bugs)}", MUTED, 12))
        x += STEP * len(bugs) + 32
    for row, (name, note, _) in enumerate(SETUPS):
        y = TOP + ROW * row
        parts.append(f'<line x1="20" x2="{WIDTH - 20}" y1="{y - 4}" y2="{y - 4}" stroke="{LINE}"/>')
        parts += [text(20, y + 22, name, weight=600), text(20, y + 40, note, MUTED, 12)]
    parts.append(text(20, height - 16, "gym, food, tickets, tasks: 1,100 to 1,300 lines of Python each. market: about 5,800 lines.", MUTED, 12))
    return "\n".join(parts + ["</svg>"]) + "\n"


if __name__ == "__main__":
    (HERE / "chart.svg").write_text(draw())
    print("Written: benchmark/chart.svg")
