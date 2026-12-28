"""The page for Hacker vs Builder: type an idea, watch the agents build, attack and fix the site.

    python studio.py [PORT]

It opens http://localhost:7700 and works only on this computer. Ctrl-C stops it, and a run that is still going.
The work itself is done by run.py and open_site.py. This file only starts them and shows what they save.
"""
import atexit
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import design
import project
import ready
import referee
import replay
from report import counts
from run import SITES, read_checks, read_lessons, write_checks, write_lessons, write_project

HERE = Path(__file__).resolve().parent
PAGE = HERE / "studio.html"
LONGEST_AGENT = 31 * 60  # seconds; a run that saved nothing for longer than this is not working any more
LOW_DISK_GB = 5
PAGE_RULES = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; "
    "img-src 'self' data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
)


def stop_group(process, *signals):
    """Ask a program and everything it started to stop, more firmly each time."""
    for number in signals:
        if process.poll() is not None:
            return
        try:
            os.killpg(process.pid, number)
            process.wait(15)
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


class Job:
    """One run of run.py. Its output becomes the log that the page shows."""

    def __init__(self, arguments, site=None):
        self.site, self.lines, self.stopping = site, [], False
        self.started = time.time()
        self.process = subprocess.Popen(
            [sys.executable, "-u", str(HERE / "run.py"), *arguments], cwd=HERE, text=True, start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )  # fmt: skip
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        for line in self.process.stdout:
            line = line.rstrip()
            if line.startswith("Site:   "):
                self.site = Path(line[8:]).name
                self.keep(*self.lines)
            elif line and not line.startswith(("Report: ", "To go on later: ")):
                self.lines.append(line)
                self.keep(line)
        self.process.wait()

    def keep(self, *lines):
        if self.site and lines:
            with (SITES / self.site / "log.txt").open("a") as file:
                file.writelines(line + "\n" for line in lines)

    @property
    def alive(self):
        return self.process.poll() is None or self.reader.is_alive()

    def stop(self):
        self.stopping = True
        # Only run.py itself gets the signal: it stops its agents and saves its state.
        if self.process.poll() is None:
            self.process.terminate()


class Shown:
    """One finished site, open in the browser through open_site.py."""

    def __init__(self, site):
        self.site, self.port = site, free_port()
        self.output = tempfile.TemporaryFile("w+")
        self.process = subprocess.Popen(
            [sys.executable, "-u", str(HERE / "open_site.py"), str(SITES / site), str(self.port)], cwd=HERE,
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=self.output, stderr=subprocess.STDOUT,
        )  # fmt: skip

    def wait(self, seconds=45):
        """Empty if the site answers, otherwise what went wrong."""
        end = time.time() + seconds
        while time.time() < end and self.process.poll() is None:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=2).close()
                return ""
            except urllib.error.HTTPError:
                return ""  # it answers, even if its first page has a problem
            except OSError:
                time.sleep(0.3)
        self.output.seek(0)
        return self.output.read()[-1500:].strip() or "The site did not start."

    def stop(self):
        stop_group(self.process, signal.SIGTERM, signal.SIGKILL)  # a program started in the background ignores SIGINT
        end = time.time() + 5
        while time.time() < end and answers(self.port):  # so that the next site gets the same address
            time.sleep(0.1)


def answers(port):
    with socket.socket() as test:
        return test.connect_ex(("127.0.0.1", port)) == 0


def free_port():
    for port in range(8000, 8100):
        if not answers(port):
            return port
    raise HTTPException(503, "No free port between 8000 and 8099.")


class Start(BaseModel):
    idea: str = Field("", max_length=6000)
    demo: bool = False
    site: str = ""
    change: str = Field("", max_length=3000)
    remember: bool = False
    rounds: int = Field(2, ge=1, le=5)
    browser: bool = False
    team: bool = False
    project: str = Field("", max_length=1000)
    mine: bool = False
    about: str = Field("", max_length=3000)
    begins: str = Field("", max_length=200)
    strong: bool = False
    ready: bool = False


class Check(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class Place(BaseModel):
    path: str = Field("", max_length=1000)


class Chosen(BaseModel):
    site: str


class Settings(Chosen):
    values: dict[str, str]


class Bug(Chosen):
    bug: str


class Lesson(BaseModel):
    text: str


def folder_of(site):
    """The folder of a saved run. A name that is not exactly one of them is refused."""
    folder = SITES / site
    if site in ("", ".", "..") or "/" in site or "\\" in site or not (folder / "results.json").is_file():
        raise HTTPException(404, "There is no such site.")
    return folder


def load(folder):
    try:
        state = json.loads((folder / "results.json").read_text())
        counts(state), state["idea"], state["status"], state["started"]
        return state
    except (OSError, ValueError, KeyError, TypeError):
        return None


def setting_names(folder):
    """Names of settings that the site reads from outside, such as the owner's login."""
    names = []
    for file in sorted((folder / "app").rglob("*.py")):
        names += re.findall(r"""(?:environ(?:\.get\(|\[)|getenv\()\s*["']([A-Z][A-Z0-9_]*)["']""", file.read_text(errors="replace"))
    own = {"SAMPLE_DATA", "PUBLIC_ADDRESS"}  # start.py sets these, not the owner on this page
    return [name for name in dict.fromkeys(names) if name not in own]


def settings_file(folder, name):
    """Google's keys belong to the owner, not to one site, so all sites share them."""
    return SITES / "google.env" if name.startswith("GOOGLE_") else folder / "site.env"


def read_settings(file):
    lines = file.read_text().splitlines() if file.is_file() else []
    return dict(line.split("=", 1) for line in lines if "=" in line)


def saved_settings(folder):
    return {**read_settings(SITES / "google.env"), **read_settings(folder / "site.env")}


def save_settings(file, values):
    env = {**read_settings(file), **values}
    file.touch(0o600)
    file.chmod(0o600)
    file.write_text("".join(f"{name}={value}\n" for name, value in env.items()))


def behind(folder):
    """What the site has behind its page: the addresses of its server and the tables of its database. No contents."""
    files = {f: f.read_text(errors="replace") for f in sorted((folder / "app").rglob("*")) if f.suffix in (".py", ".html", ".css", ".js", ".sql")}
    code = {f: text for f, text in files.items() if f.suffix == ".py"}
    found = [m for text in code.values() for m in re.findall(r"""@\w+\.(get|post|put|patch|delete)\(\s*["']([^"']+)["']""", text)]
    tables = [{"name": name, "rows": None} for text in code.values()
              for name in re.findall(r"CREATE TABLE(?: IF NOT EXISTS)?\s+[\"'`]?(\w+)", text, re.I)]  # fmt: skip
    database = folder / "data/site.db"
    if database.is_file():
        try:
            con = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=1)
            try:
                names = [n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
                quoted = {n: '"' + n.replace('"', '""') + '"' for n in names}
                tables = [{"name": n, "rows": con.execute(f"SELECT COUNT(*) FROM {quoted[n]}").fetchone()[0]} for n in names]
            finally:
                con.close()
        except sqlite3.Error:
            pass  # busy or damaged: the names from the code are enough
    return {
        "files": [{"name": str(f.relative_to(folder)), "lines": text.count("\n") + 1} for f, text in files.items()],
        "folder": str(folder),
        "addresses": [f"{method.upper()} {path}" for method, path in found],
        "tables": list({t["name"]: t for t in tables}.values()),
    }


def readable(test):
    """A test for the page, without the fixture that the program added to it."""
    return test.read_text(errors="replace").split("# ---- Added by Hacker vs Builder")[0].strip() if test.is_file() else ""


def own_checks(folder, state):
    """The owner's permanent checks on this site, with the test that was used for each."""
    shown = []
    for check in state.get("checks", []):
        test = folder / "checks" / f"test_{Path(check['id']).name}.py"
        code = readable(test) if check["status"] in ("holds", "fixed", "broken") else ""
        shown.append({**{k: check.get(k) for k in ("text", "status", "note")}, "code": code})
    return shown


def for_customers(folder, state):
    """The last answer to "is it ready?", or that the site changed since."""
    report = state.get("ready")
    if not report or not state["built"]:
        return None
    now = ready.again(report, folder, state)
    return {**(now or report), "old": now is None, "ready": bool(now and now["ready"])}


def own_project(folder, state):
    """What the page shows about the owner's own project. Settings are shown only by name."""
    about = state.get("project")
    if not about:
        return None
    plan, ready = about.get("plan") or {}, (folder / "original").is_dir() and (folder / "app").is_dir()
    return {
        "source": about["source"], "start": plan.get("start", ""), "left_out": about["left_out"], "own_results": about.get("own_results"),
        "not_run": about.get("own_files_not_run", []), "applied": about.get("applied"),
        "changes": project.changes(folder / "original", folder / "app") if ready and state["built"] else [],
    }  # fmt: skip


def make_app():
    lock = threading.Lock()
    now = {"job": None, "shown": None}

    def close_everything():
        job, shown = now["job"], now["shown"]
        if job and job.alive:
            job.stop()
            job.reader.join(30)
        if shown:
            shown.stop()

    @asynccontextmanager
    async def life(_):
        yield
        close_everything()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.close_everything = close_everything
    app.state.now = now

    @app.middleware("http")
    async def only_this_page(request: Request, call_next):
        """Other websites must not be able to start runs. They cannot send this header without permission."""
        if request.method != "GET" and request.headers.get("x-studio") != "1":
            return JSONResponse({"detail": "Only the page itself may do this."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = PAGE_RULES
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    def running():
        return now["job"] if now["job"] and now["job"].alive else None

    def status_of(name, state):
        """What the page shows. A run without its program was cut off, or belongs to a terminal."""
        job = running()
        if job and job.site == name:
            return "running"
        if state["status"] != "running":
            return state["status"]
        saved = datetime.fromisoformat(state.get("updated") or state["started"]).timestamp()
        return "elsewhere" if time.time() - saved < LONGEST_AGENT else "stopped"

    def summary(name, state):
        return {
            "site": name, "idea": state["idea"], "demo": state["demo"], "own": bool(state.get("project")), "status": status_of(name, state),
            "started": state["started"], "built": state["built"], "counts": counts(state),
        }  # fmt: skip

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    @app.get("/api/state")
    def state():
        sites = []
        for file in SITES.glob("*/results.json"):
            saved = load(file.parent)
            if saved:
                sites.append(summary(file.parent.name, saved))
        sites.sort(key=lambda s: s["started"], reverse=True)
        job, shown = now["job"], now["shown"]
        free = shutil.disk_usage(HERE).free / 1e9
        return {
            "sites": sites,
            "job": job and {
                "site": job.site, "alive": job.alive, "stopping": job.stopping,
                "seconds": round(time.time() - job.started), "lines": job.lines[-5:],
            },
            "shown": shown and shown.process.poll() is None and {"site": shown.site, "port": shown.port} or None,
            "lessons": read_lessons(SITES), "checks": read_checks(SITES),
            "low_disk": round(free, 1) if free < LOW_DISK_GB else None,
        }  # fmt: skip

    @app.get("/api/run/{site}")
    def one_run(site: str):
        folder = folder_of(site)
        saved = load(folder)
        if not saved:
            raise HTTPException(404, "This run cannot be read.")
        findings = []
        for finding in saved["findings"]:
            test = folder / "bugs" / Path(finding["file"]).name
            code = readable(test)
            has_both = bool(finding.get("versions")) and (folder / "replay" / Path(finding["versions"]).name / "new/app").is_dir()
            findings.append({**finding, "code": code, "replay": has_both and finding["status"] == "fixed"})
        log = folder / "log.txt"
        env = saved_settings(folder)
        return {
            **summary(site, saved),
            "message": saved["message"], "round": saved["round"], "updated": saved.get("updated"),
            "features": saved["features"], "repairs": saved["repairs"], "findings": findings,
            "agents": [{k: a.get(k) for k in ("agent", "round", "ok", "seconds", "summary")} for a in saved["agents"]],
            "log": log.read_text(errors="replace").splitlines()[-300:] if log.is_file() else [],
            "needs": saved.get("needs", ""), "changes": saved.get("changes", []), "change": saved.get("change", ""),
            "design": saved.get("design", []), "design_checks": design.CHECKS, "design_pass": design.PASS,
            "checks": own_checks(folder, saved), "customers": for_customers(folder, saved), "wants_ready": bool(saved.get("wants_ready")), "behind": behind(folder), "project": own_project(folder, saved),
            "settings": [{"name": n, "saved": n in env} for n in setting_names(folder)],
        }  # fmt: skip

    @app.get("/api/picture/{site}/{look}/{size}/{number}")
    def picture(site: str, look: int, size: Literal["desktop", "phone"], number: int):
        """One of the pictures that the design judge looked at."""
        file = folder_of(site) / "design" / f"look_{look}" / f"{size}_{number}.jpg"
        if not file.is_file():
            raise HTTPException(404, "There is no such picture.")
        return FileResponse(file, media_type="image/jpeg")

    @app.post("/api/start", status_code=202)
    def start(wish: Start):
        idea, change = wish.idea.strip(), wish.change.strip()
        if wish.site:
            state = load(folder_of(wish.site))
            if not state:
                raise HTTPException(404, "This run cannot be read.")
            if status_of(wish.site, state) == "elsewhere":
                raise HTTPException(409, "This run may still be going in a terminal.")
            arguments = ["--continue", str(SITES / wish.site)]
            if change and state.get("project"):
                raise HTTPException(409, "The Builder changes only sites that were made here, not your own project.")
            if change:
                if not state["built"]:
                    raise HTTPException(409, "This site is not built yet.")
                arguments += [f"--change={change}"] + (["--remember"] if wish.remember else [])
        elif wish.project:
            if not wish.mine:
                raise HTTPException(422, "Confirm first that this is your own code, or that you may test it.")
            try:
                source = project.check_source(wish.project)
            except project.NotPossible as problem:
                raise HTTPException(422, str(problem))
            arguments = [f"--project={source}", "--mine", f"--about={wish.about.strip()}", f"--start={wish.begins.strip()}"]
        elif wish.demo:
            arguments = ["--demo"]
        elif idea:
            # After "--", so an idea that starts with a dash is not read as an option.
            arguments = []
        else:
            raise HTTPException(422, "Write your idea first.")
        if wish.ready and (wish.project or wish.demo or wish.site and (state.get("project") or state["demo"])):
            raise HTTPException(409, "Only a site that was built here from your idea can be made ready for customers.")
        arguments += ["--ready"] if wish.ready else ["--rounds", str(wish.rounds)]
        arguments += ["--browser"] if wish.browser and not wish.project and not wish.ready else []
        if wish.team and wish.strong:
            raise HTTPException(422, "Choose the stronger Hunter or the four specialists, not both.")
        arguments += [] if wish.ready else ["--team"] if wish.team else ["--strong"] if wish.strong else []
        arguments += ["--", idea] if not wish.site and not wish.demo and not wish.project else []
        with lock:
            if running():
                raise HTTPException(409, "A run is still going. Wait for it, or stop it first.")
            if wish.site and now["shown"] and now["shown"].site == wish.site:
                now["shown"].stop()
                now["shown"] = None
            now["job"] = Job(arguments, wish.site or None)
        return {"ok": True}

    @app.post("/api/stop")
    def stop():
        job = running()
        if job:
            job.stop()
        return {"ok": True}

    @app.post("/api/open")
    def open_site(chosen: Chosen):
        folder = folder_of(chosen.site)
        if (load(folder) or {}).get("project"):
            raise HTTPException(409, "Start your own project yourself, the way you always do.")
        if not (folder / "app/main.py").is_file():
            raise HTTPException(409, "This site is not built yet.")
        with lock:
            job, shown = running(), now["shown"]
            if job and job.site == chosen.site:
                raise HTTPException(409, "The agents are still working on this site.")
            if shown and shown.site == chosen.site and shown.process.poll() is None:
                return {"port": shown.port}
            if shown:
                shown.stop()
            now["shown"] = shown = Shown(chosen.site)
            problem = shown.wait()
            if problem:
                shown.stop()
                now["shown"] = None
                raise HTTPException(502, problem)
        return {"port": shown.port}

    @app.post("/api/close")
    def close_site():
        with lock:
            if now["shown"]:
                now["shown"].stop()
                now["shown"] = None
        return {"ok": True}

    @app.post("/api/settings")
    def settings(chosen: Settings):
        folder = folder_of(chosen.site)
        known = setting_names(folder)
        if any(name not in known for name in chosen.values):
            raise HTTPException(422, "This site has no such setting.")
        if any(re.search(r"[\x00-\x1f\x7f]", value) or len(value) > 500 for value in chosen.values.values()):
            raise HTTPException(422, "A setting must be one line of at most 500 characters.")
        if chosen.values.get("RAZORPAY_KEY_ID", "").strip().startswith("rzp_live_"):
            raise HTTPException(422, "Use the test keys here. The live keys belong only at the host where your site is open for everybody.")
        with lock:
            for file in {settings_file(folder, name) for name in chosen.values}:
                save_settings(file, {n: v.strip() if n.startswith(("GOOGLE_", "RAZORPAY_")) else v for n, v in chosen.values.items()
                                     if v and settings_file(folder, n) == file})  # fmt: skip
            if now["shown"] and now["shown"].site == chosen.site:  # it reads them only when it starts
                now["shown"].stop()
                now["shown"] = None
        return {"ok": True}

    @app.post("/api/files")
    def show_files(chosen: Chosen):
        """Show the site's folder in the Finder, as a complete project."""
        folder = folder_of(chosen.site)
        own = (load(folder) or {}).get("project")
        if not own and not (folder / "app/main.py").is_file():
            raise HTTPException(409, "This site is not built yet.")
        if not own:
            write_project(folder, load(folder)["idea"])
        if subprocess.run(["open", str(folder)], capture_output=True).returncode:
            raise HTTPException(502, f"The folder could not be opened. It is here: {folder}")
        return {"ok": True}

    @app.post("/api/folders")
    def folders(place: Place):
        """The folders to choose from on the start page. Only names, and only in the owner's home folder."""
        return project.look_around(place.path)

    @app.post("/api/apply")
    def apply(chosen: Chosen):
        """Put the repairs into the owner's own folder. Only the button for it calls this, after a question."""
        folder = folder_of(chosen.site)
        with lock:
            state, job = load(folder), running()
            if not state or not state.get("project"):
                raise HTTPException(409, "This is not a project of your own.")
            if job and job.site == chosen.site:
                raise HTTPException(409, "The agents are still working on this project.")
            backup = folder / f"before_fixes_{datetime.now():%Y%m%d-%H%M%S}"
            try:
                files = project.apply_changes(state["project"]["source"], folder / "original", folder / "app", backup)
            except (project.NotPossible, OSError) as problem:
                raise HTTPException(409, str(problem))
            state["project"]["applied"] = {"files": files, "backup": str(backup), "when": datetime.now().isoformat(timespec="seconds")}
            (folder / "results.json").write_text(json.dumps(state, indent=2))
        return {"files": files}

    @app.post("/api/replay")
    def watch(chosen: Bug):
        """Run the test of a repaired bug again, on the site from before and after the fix."""
        folder = folder_of(chosen.site)
        finding = next((f for f in load(folder)["findings"] if f["id"] == chosen.bug), None)
        if not finding:
            raise HTTPException(404, "There is no such bug.")
        job = running()
        if job and job.site == chosen.site:
            raise HTTPException(409, "The agents are still working on this site.")
        try:
            return replay.replay(folder, finding)
        except (replay.NoReplay, referee.DockerProblem) as problem:
            raise HTTPException(409, str(problem))

    @app.post("/api/check")
    def add_check(check: Check):
        """A bug that the owner found. Every later attack checks it with a test."""
        text = " ".join(check.text.split())
        if not text:
            raise HTTPException(422, "Describe the bug first.")
        with lock:
            checks = read_checks(SITES)
            if text not in checks:
                write_checks([*checks, text], SITES)
        return {"ok": True}

    @app.post("/api/uncheck")
    def remove_check(check: Check):
        with lock:
            write_checks([text for text in read_checks(SITES) if text != check.text], SITES)
        return {"ok": True}

    @app.post("/api/forget")
    def forget(lesson: Lesson):
        with lock:
            write_lessons([text for text in read_lessons(SITES) if text != lesson.text], SITES)
        return {"ok": True}

    return app


def main():
    import uvicorn

    if len(sys.argv) > 2 or (len(sys.argv) == 2 and not sys.argv[1].isdigit()):
        sys.exit(__doc__)
    port = int(sys.argv[1]) if len(sys.argv) == 2 else 7700
    with socket.socket() as test:
        if not test.connect_ex(("127.0.0.1", port)):
            sys.exit(f"Port {port} is in use. Is the page open already? Try http://localhost:{port} or another port.")
    app = make_app()
    atexit.register(app.state.close_everything)
    address = f"http://localhost:{port}"
    print(f"Open {address} (Ctrl-C stops it)", flush=True)
    if not os.environ.get("STUDIO_NO_BROWSER"):
        threading.Timer(1, webbrowser.open, [address]).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
