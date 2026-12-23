#!/usr/bin/env python3
"""Stands in for `claude`. Copies prepared files into the agent's folder instead of thinking.

FAKE_DIR/<agent>/<call number>/ or FAKE_DIR/<agent>/any/ holds the files.
FAKE_DIR/<agent>/error.txt makes that agent answer with this error.
"""
import json
import os
import shutil
import sys
from pathlib import Path

folder = Path(os.environ["FAKE_DIR"])
if sys.argv[1:] == ["auth", "status"]:
    print(json.dumps({"loggedIn": not (folder / "signed_out").exists()}))
    sys.exit()

agent = sys.argv[sys.argv.index("--agent") + 1]
assert (Path(".claude/agents") / f"{agent}.md").is_file()
prompt = sys.stdin.read()
mine = folder / agent
mine.mkdir(exist_ok=True)
call = len(list(mine.glob("prompt_*.txt"))) + 1
(mine / f"prompt_{call}.txt").write_text(prompt)
(mine / f"files_{call}.txt").write_text("\n".join(sorted(str(p) for p in Path(".").rglob("*") if p.is_file())))
if (mine / "error.txt").exists():
    print(json.dumps({"is_error": True, "result": (mine / "error.txt").read_text()}))
    sys.exit(1)
for source in (mine / str(call), mine / "any"):
    if source.is_dir():
        shutil.copytree(source, ".", dirs_exist_ok=True)
        break
print(json.dumps({"is_error": False, "result": f"{agent} is done", "usage": {"output_tokens": 0}}))
