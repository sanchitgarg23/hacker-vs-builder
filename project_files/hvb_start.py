"""Starts the owner's FastAPI app inside the sealed container, on a fresh copy that it may write to."""
import importlib
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRESH = Path("/tmp/project")
plan = json.loads((HERE / "plan.json").read_text())
root = FRESH / plan["root"]


def prepare():
    if not FRESH.exists():
        shutil.copytree(HERE / "project", FRESH)
        os.environ.update(plan["env"])
        os.chdir(root)
        sys.path.insert(0, str(root))


def load():
    prepare()
    module, name = plan["start"].split(":")
    app = getattr(importlib.import_module(module), name.removesuffix("()"))
    return app() if name.endswith("()") else app


if __name__ == "__main__":
    from fastapi.testclient import TestClient

    app = load()
    with TestClient(app, raise_server_exceptions=False) as client:
        client.get("/")
        try:
            paths = app.openapi()["paths"]
            routes = [f"{method.upper()} {path}" for path, does in paths.items() for method in does]
        except Exception:
            routes = [f"{'/'.join(sorted(r.methods))} {r.path}" for r in app.routes if getattr(r, "methods", None)]
    Path("/out/start.json").write_text(json.dumps({"routes": routes}))
