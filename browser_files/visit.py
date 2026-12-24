"""Runs a visitor's steps in the browser and saves what the screen shows. Used by browser_tool.py."""
import tempfile
import traceback
from pathlib import Path

import browser_fixtures as tools

size = Path("/work/size.txt").read_text()
with tempfile.TemporaryDirectory() as folder, tools.running_site(Path(folder) / "site.db") as site_url:
    with tools.running_browser() as browser:
        page = tools.new_page(browser, size)
        page.on("dialog", lambda dialog: (print(f"[dialog] {dialog.type}: {dialog.message}"), dialog.accept()))
        page.on("console", lambda message: print(f"[console {message.type}] {message.text}"))
        shots = []

        def shot(target=None):
            if len(shots) < 4:
                shots.append(f"/out/shot_{len(shots) + 1}.jpg")
                (target or page).screenshot(path=shots[-1], type="jpeg", quality=60, scale="css")

        names = {"page": page, "settle": tools.settled, "shot": shot, "site_url": site_url,
                 "open_page": lambda size="desktop": tools.new_page(browser, size)}  # fmt: skip
        try:
            exec(compile(Path("/work/steps.py").read_text(), "steps.py", "exec"), names)
        except Exception:
            print(traceback.format_exc(limit=-3))
        if not shots:
            shot()
        for error in page.script_errors:
            print("[script error]", error)
