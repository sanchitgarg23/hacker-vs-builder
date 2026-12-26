"""Takes the pictures for the design judge: the start page and one view of each kind, on desktop and phone."""
import json
import re
import tempfile
from pathlib import Path

import browser_fixtures as tools

MOST_VIEWS = 6
LONGEST = {"desktop": 2000, "phone": 1700}  # pixels of a long page that one picture shows
ADDRESSES = "[...document.querySelectorAll('a[href^=\"#\"]')].map(a => a.getAttribute('href'))"
WIDTH = "[document.documentElement.scrollWidth, innerWidth]"


def kinds(addresses):
    """One address of each kind: #/product/1 and #/product/2 are the same kind."""
    found = {}
    for address in addresses:
        path = address.split("?")[0]
        if re.fullmatch(r"#/[\w/-]+", path):
            found.setdefault("/".join(path.split("/")[:2]) + ("/…" if path.count("/") > 1 else ""), address)
    login = [k for k in found if re.search("log-?in|sign-?in", k)]
    items = [k for k in found if k.endswith("…")]  # the page of one thing says more than an empty cart
    return [found[k] for k in dict.fromkeys(login + items + list(found))]


views = []
with tempfile.TemporaryDirectory() as folder, tools.running_site(Path(folder) / "site.db"):
    with tools.running_browser() as browser:
        addresses = [""]
        for size in ("desktop", "phone"):
            page = tools.new_page(browser, size)
            if size == "desktop":
                addresses += kinds(page.evaluate(ADDRESSES))
            seen = {}
            for address in addresses:
                if len(seen) == MOST_VIEWS:
                    break
                view = {"picture": f"{size}_{len(seen) + 1}.jpg", "address": address or "start page"}
                try:
                    if address:
                        page.evaluate("address => { location.hash = address }", address)
                        tools.settled(page)
                        page.evaluate("scrollTo(0, 0)")
                    text = page.evaluate("document.body.innerText")
                    if text in seen.values():
                        continue  # for example, two views that both ask for a login
                    wide, room = page.evaluate(WIDTH)
                    view["too_wide"] = max(0, wide - room)
                    height = min(page.evaluate("document.documentElement.scrollHeight"), LONGEST[size])
                    height = max(height, page.viewport_size["height"])
                    page.screenshot(path=f"/out/{view['picture']}", type="jpeg", quality=65, scale="css", full_page=True,
                                    clip={"x": 0, "y": 0, "width": room, "height": height})  # fmt: skip
                    views.append(view)
                    seen[address] = text
                except Exception as problem:
                    print(f"No picture of {view['address']} on {size}: {str(problem)[:200]}")
            if size == "desktop":
                addresses = list(seen)  # the phone shows the same views
            for error in dict.fromkeys(page.script_errors):
                print(f"Script error on {size}: {error[:300]}")
Path("/out/views.json").write_text(json.dumps(views))
