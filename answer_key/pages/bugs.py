"""The 3 planted page bugs, each as one change to the clean page. SECRET: agents never get this folder.

    python answer_key/pages/bugs.py     writes page_store/buggy again from page_store/clean
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CLEAN, BUGGY = ROOT / "page_store/clean", ROOT / "page_store/buggy"
PAGE = "app/static/index.html"

BUGS = {
    1: {
        "kind": "wrong number",
        "title": "My orders shows a total that ignores the quantities",
        "clean": "(${money(order.total_cents)})",
        "buggy": "(${money(order.items.reduce((sum, i) => sum + i.price_cents, 0))})",
    },
    2: {
        "kind": "missing error message",
        "title": "Placing an order without being logged in does nothing and says nothing",
        "clean": 'el("order-form").addEventListener("submit", event => {\n  event.preventDefault();\n',
        "buggy": 'el("order-form").addEventListener("submit", event => {\n  event.preventDefault();\n  if (!token) return;\n',
    },
    3: {
        "kind": "layout does not fit a phone",
        "title": "On a phone, a placed order runs off the screen",
        "clean": "#orders li { overflow-wrap: anywhere; }",
        "buggy": "#orders li { white-space: nowrap; }",
    },
}


def write_version(target, bugs):
    """A copy of the clean store with the chosen bugs."""
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(CLEAN, target, ignore=shutil.ignore_patterns("__pycache__"))
    page = (target / PAGE).read_text()
    for number in bugs:
        bug = BUGS[number]
        if page.count(bug["clean"]) != 1:
            raise ValueError(f"bug {number}: its place in the page is not unique")
        page = page.replace(bug["clean"], bug["buggy"])
    (target / PAGE).write_text(page)


if __name__ == "__main__":
    write_version(BUGGY, BUGS)
    print("Written: page_store/buggy")
