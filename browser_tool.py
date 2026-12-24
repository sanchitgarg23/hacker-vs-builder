"""Gives the Browser Tester a real browser: a small MCP server that Claude Code starts for that one agent.

    python browser_tool.py SITE_FOLDER AGENT_FOLDER LOG_FILE

The steps and tests run in the sealed container of browser.py, never on this computer.
"""
import base64
import json
import re
import sys
import time
from pathlib import Path

import browser
from referee import DockerProblem

TOOLS = [
    {
        "name": "use_site",
        "description": (
            "Use the site as a new visitor, on a fresh copy with an empty database. `steps` is Python code for Playwright's "
            "sync API. Ready to use: `page` (the site is open), `settle(page)` (wait until the page is quiet), `shot()` "
            "(take a picture now, 4 at most; `shot(page.locator(...))` for one part), `open_page('phone')` (one more visitor) "
            "and `site_url`. `print` what you want to read. Without `shot()` you get one picture at the end. "
            "Nothing is kept between calls."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "steps": {"type": "string", "description": "Python code. May be empty, to look at the start page."},
                "size": {"type": "string", "enum": ["desktop", "phone"]},
            },
            "required": ["steps", "size"],
        },
    },
    {
        "name": "try_test",
        "description": "Run one of your test files from new_tests/ once. Returns pass, fail or invalid, with the reason.",
        "inputSchema": {
            "type": "object",
            "properties": {"file": {"type": "string", "description": "For example test_1.py"}},
            "required": ["file"],
        },
    },
]


def text(words):
    return {"type": "text", "text": words or "(nothing was printed)"}


def use_site(site, folder, steps, size):
    if size not in ("desktop", "phone"):
        raise ValueError("size must be desktop or phone")
    output, pictures = browser.visit(site, steps, size)
    images = [{"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(p).decode()} for p in pictures]
    return [text(output), *images]


def try_test(site, folder, file):
    path = folder / "new_tests" / Path(file).name
    if not re.fullmatch(r"test_\w+\.py", path.name) or path.is_symlink() or not path.is_file():
        raise ValueError(f"there is no new_tests/{path.name}")
    result = browser.judge_once(site, path)
    return [text(f"{result.result}\n{result.detail}")]


def answer(request, site, folder, log):
    method, params = request["method"], request.get("params") or {}
    if method == "initialize":
        return {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "browser", "version": "1"},
        }
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        started, values = time.time(), params.get("arguments") or {}
        try:
            content, error = {"use_site": use_site, "try_test": try_test}[params["name"]](site, folder, **values), False
        except (ValueError, TypeError, KeyError, OSError, DockerProblem) as problem:
            content, error = [text(f"Error: {problem}")], True
        with log.open("a") as file:
            entry = {"tool": params.get("name"), **values, "seconds": round(time.time() - started, 1)}
            entry["output"] = content[0]["text"][:3000]
            file.write(json.dumps(entry) + "\n")
        return {"content": content, "isError": error}
    return {}


def main():
    site, folder, log = (Path(value) for value in sys.argv[1:4])
    for line in sys.stdin:
        request = json.loads(line)
        if "id" in request:  # the others are notifications
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": answer(request, site, folder, log)}), flush=True)


if __name__ == "__main__":
    main()
