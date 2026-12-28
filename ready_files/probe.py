"""Runs inside the sealed container. Opens the site the way customers would get it and tries to break it. No AI.

Writes /out/probe.json: for each check, true, false or null (could not be checked), and what was seen.
"""
import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOST, PASSWORD = "shop.example", "Correct-horse-9-" + secrets.token_hex(4)
OWNER = {"OWNER_NAME": "Probe Owner 7431", "OWNER_CONTACT": "owner-7431@example.com"}
MANY, SECONDS, SLOWEST = 40, 8, 3.0
LONG = 180  # seconds for the bad input, at most
results = {}
visitors = iter(range(1, 60_000))


def visitor():
    """A new visitor's address for each request, so that the request limit does not hide other problems."""
    n = next(visitors)
    return f"198.{18 + n // 65536}.{n // 256 % 256}.{n % 256}"


class Site:
    """The site, started like on a real host."""

    def __init__(self, name, port, **env):
        self.data, self.port, self.env = Path("/data") / name, port, env
        self.data.mkdir(exist_ok=True)
        self.start()

    @property
    def database(self):
        return self.data / "live.db"

    def start(self):
        env = {**os.environ, "PUBLIC_ADDRESS": f"https://{HOST}", "DATA_FOLDER": str(self.data), **OWNER, **self.env}
        code = f"import sys; sys.path.insert(0, '/work'); import start; start.serve({self.port}, practice_is_ok=True)"
        self.log = open(f"/data/{self.data.name}.log", "a+")
        self.process = subprocess.Popen([sys.executable, "-c", code], cwd="/work", env=env, stdout=self.log, stderr=self.log)
        end = time.time() + 40
        while time.time() < end and self.process.poll() is None:
            try:
                if self.ask("GET", "/healthz")[0] == 200:
                    return
            except OSError:
                time.sleep(0.2)
        self.log.seek(0)
        raise RuntimeError("The site does not start: " + self.log.read()[-1500:])

    def stop(self, how=signal.SIGTERM):
        self.process.send_signal(how)
        self.process.wait(20)

    def ask(self, method, path, body=None, token=None, headers=None, raw=None, connection=None, timeout=15):
        send = {"Host": HOST, "X-Forwarded-Proto": "https", "X-Forwarded-For": visitor(), **(headers or {})}
        if token:
            send["Authorization"] = "Bearer " + token
        if body is not None or raw is not None:
            send.setdefault("Content-Type", "application/json")
            raw = raw if raw is not None else json.dumps(body).encode()
        line = connection or http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            line.request(method, path, raw, send)
            answer = line.getresponse()
            return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer.read()
        finally:
            if not connection:
                line.close()

    def sign_up(self, email=None, password=PASSWORD, **more):
        status, _, text = self.ask("POST", "/api/signup", {"email": email or f"{secrets.token_hex(6)}@example.com", "password": password}, **more)
        if status != 201:
            raise RuntimeError(f"signing up answers {status}: {text[:200]!r}")
        return json.loads(text)["token"]

    def can_log_in(self, email):
        return self.ask("POST", "/api/login", {"email": email, "password": PASSWORD})[0] == 200


def check(name):
    def keep(function):
        try:
            ok, seen = function()
        except Exception as problem:
            ok, seen = None, f"This could not be checked: {type(problem).__name__}: {problem}"
        results[name] = {"ok": ok, "seen": str(seen)[:1500]}
        print(name, ok, str(seen)[:200], flush=True)

    return keep


def read(database, question="", values=()):
    con = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=20)
    try:
        return con.execute(question, values).fetchall()
    finally:
        con.close()


def tables(database):
    names = [n for (n,) in read(database, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {n: read(database, 'SELECT * FROM "' + n.replace('"', '""') + '"') for n in names}


def columns(database, table):
    return [row[1] for row in read(database, 'PRAGMA table_info("' + table.replace('"', '""') + '")')]


# ---------- The addresses of the site and bad input for them ----------


def all_addresses():
    """Every address of the server with the form of its input, from the site's own description."""
    code = ("import json, sys; sys.path.insert(0, '/work'); from app.main import create_app; "
            "print('\\n@@' + json.dumps(create_app('/data/describe.db').openapi()))")  # fmt: skip
    done = subprocess.run([sys.executable, "-c", code], cwd="/work", capture_output=True, text=True, timeout=60)
    description = json.loads(done.stdout.split("\n@@", 1)[1])
    found = []
    for path, methods in description["paths"].items():
        for method, about in methods.items():
            if method in ("get", "post", "put", "patch", "delete"):
                body = about.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
                found.append((method.upper(), path, about.get("parameters", []), full(body, description) if body else None))
    return found


def full(schema, description, depth=0):
    """A form with its references filled in."""
    if depth > 6 or not isinstance(schema, dict):
        return {}
    if "$ref" in schema:
        target = description
        for part in schema["$ref"].lstrip("#/").split("/"):
            target = target[part]
        return full(target, description, depth + 1)
    for several in ("anyOf", "allOf", "oneOf"):
        if schema.get(several):
            chosen = [s for s in schema[several] if s.get("type") != "null"] or schema[several]
            return full(chosen[0], description, depth + 1)
    done = dict(schema)
    if "properties" in done:
        done["properties"] = {k: full(v, description, depth + 1) for k, v in done["properties"].items()}
    if "items" in done:
        done["items"] = full(done["items"], description, depth + 1)
    return done


def ordinary(schema, name=""):
    """Something that the form would accept."""
    if schema.get("enum"):
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        return {k: ordinary(v, k) for k, v in schema.get("properties", {}).items()}
    if kind == "array":
        return [ordinary(schema.get("items", {}), name)]
    if kind in ("integer", "number"):
        return max(schema.get("minimum", 1), schema.get("exclusiveMinimum", 0) + 1)
    if kind == "boolean":
        return True
    if "email" in name.lower() or schema.get("format") == "email":
        return f"{secrets.token_hex(5)}@example.com"
    if "password" in name.lower():
        return PASSWORD
    return "Test text"[: schema.get("maxLength", 99)].ljust(schema.get("minLength", 0), "x")


BAD = [None, True, -1, 0, 1.5, 10**30, -(10**30), "", " ", "\x00", "\ud800", "é😀" * 50, "x" * 100_000, "' OR 1=1 --", "../../etc/passwd",
       "NaN", "9999-99-99", [], [None], {}, {"a": {"b": []}}]  # fmt: skip
BAD_IN_ADDRESS = ["0", "-1", "9" * 30, "%00", "%ED%A0%80", "%27", "x" * 3000, "..%2f..%2fx", "1.5", "%F0%9F%98%80", "NaN"]
BAD_BODIES = [b"", b"{", b"null", b"[]", b"1", b'"x"', b"\xff\xfe\x00", b"[" * 5000, b'{"a":NaN}', b"{}"]


def requests_for(method, path, parameters, form):
    """Bad input for one address, one bad thing at a time."""
    names = re.findall(r"{(\w+)(?::\w+)?}", path)
    good = re.sub(r"{[^}]+}", "1", path)
    asked = [p for p in parameters if p.get("in") == "query"]
    usual = json.dumps(ordinary(form)).encode() if form else None
    yield good, usual
    for name in names:
        for bad in BAD_IN_ADDRESS:
            yield re.sub(r"{[^}]+}", "1", re.sub(r"{" + name + r"(?::\w+)?}", bad, path)), usual
    for parameter in asked:
        for bad in ("", *BAD_IN_ADDRESS):
            yield f"{good}?{parameter['name']}={bad}", usual
    if form is None:
        return
    for body in BAD_BODIES:
        yield good, body
    for name in form.get("properties", {}):
        for bad in BAD:
            yield good, json.dumps({**ordinary(form), name: bad}).encode()


def main():
    site = Site("main", 8000)
    empty = {name: len(rows) for name, rows in tables(site.database).items()}
    addresses = [a for a in all_addresses() if not a[1].startswith("/auth/google") and a[1] != "/api/google/finish"]

    @check("headers")
    def safe_headers():
        missing = []
        for path in ("/", "/api/nothing-here"):
            _, headers, _ = site.ask("GET", path)
            missing += [f"{name} on {path}" for name in ("content-security-policy", "x-content-type-options", "x-frame-options",
                        "referrer-policy", "strict-transport-security") if name not in headers]  # fmt: skip
        rules = site.ask("GET", "/")[1].get("content-security-policy", "")
        default = re.search(r"(?:script|default)-src ([^;]*)", rules)
        if not default or re.search(r"\*|https?:", default.group(1)):
            missing.append("a rule against scripts from other websites")
        return not missing, "Missing: " + ", ".join(missing) if missing else "All safe headers are there."

    @check("closed")
    def only_what_is_public():
        open_doors = [p for p in ("/docs", "/redoc", "/openapi.json", "/.env", "/site.env", "/data/live.db", "/app/main.py",
                                  "/static/../main.py", "/static/%2e%2e/main.py", "/..%2f..%2fdata%2flive.db")
                      if (a := site.ask("GET", p))[0] == 200 and b"<html" not in a[2][:300].lower() or a[0] == 200 and p in ("/docs", "/redoc")]  # fmt: skip
        if site.ask("GET", "/", headers={"Host": "other.example"})[0] < 400:
            open_doors.append("a wrong address in the Host header")
        status, headers, _ = site.ask("GET", "/", headers={"X-Forwarded-Proto": "http"})
        if status != 308 or not headers.get("location", "").startswith("https://"):
            open_doors.append("a visit without HTTPS")
        return not open_doors, "Open: " + ", ".join(open_doors) if open_doors else "Code, data and the technical pages are closed, and only HTTPS works."

    @check("too_big")
    def too_big():
        line = http.client.HTTPConnection("127.0.0.1", 8000, timeout=10)
        line.putrequest("POST", "/api/login", skip_host=True)
        for name, value in {"Host": HOST, "X-Forwarded-Proto": "https", "X-Forwarded-For": visitor(), "Content-Type": "application/json",
                            "Content-Length": str(50 * 1024 * 1024)}.items():  # fmt: skip
            line.putheader(name, value)
        line.endheaders()
        status = line.getresponse().status
        return status == 413, f"A request of 50 MB gets {status}."

    @check("guessing")
    def password_guessing():
        email = "guessed@example.com"
        site.sign_up(email)
        answers = [site.ask("POST", "/api/login", {"email": email, "password": f"Wrong-guess-{n}"})[0] for n in range(12)]
        one = {"X-Forwarded-For": "203.0.113.9"}
        flood = [site.ask("POST", "/api/login", {"email": f"n{n}@example.com", "password": "Wrong-guess-1"}, headers=one)[0] for n in range(45)]
        forged = [site.ask("POST", "/api/login", {"email": f"m{n}@example.com", "password": "Wrong-guess-1"},
                           headers={"X-Forwarded-For": f"10.0.0.{n}, 203.0.113.9"})[0] for n in range(3)]  # fmt: skip
        problems = [] if 429 in answers else ["12 wrong passwords for one account from different places are all allowed"]
        problems += [] if 429 in flood else ["45 tries in a row from one place are all allowed"]
        problems += [] if forged == [429] * 3 else ["a visitor can pretend to come from another place"]
        return not problems, "; ".join(problems) if problems else f"Guessing one account stops after {answers.index(429)} tries, and one visitor after {flood.index(429)}."

    @check("passwords")
    def stored_passwords():
        first, second = "stored1@example.com", "stored2@example.com"
        tokens = [site.sign_up(first), site.sign_up(second)]
        weak = {PASSWORD: "the password itself", base64.b64encode(PASSWORD.encode()).decode(): "the password in another writing"}
        weak |= {hashlib.new(kind, PASSWORD.encode()).hexdigest(): f"a quick {kind} hash" for kind in ("md5", "sha1", "sha256", "sha512")}
        weak |= {token: "a login token itself" for token in tokens}
        found = set()
        for rows in tables(site.database).values():
            for value in (v.decode("latin-1") if isinstance(v, bytes) else str(v) for row in rows for v in row if v is not None):
                found |= {what for text, what in weak.items() if text in value}
        users = next(((n, columns(site.database, n)) for n in tables(site.database) if "email" in columns(site.database, n)
                      and read(site.database, f'SELECT 1 FROM "{n}" WHERE email=?', (first,))), None)  # fmt: skip
        if users:
            for column in (c for c in users[1] if re.search("pass|hash", c, re.I)):
                a, b = (read(site.database, f'SELECT "{column}" FROM "{users[0]}" WHERE email=?', (e,))[0][0] for e in (first, second))
                if a and a == b:
                    found.add("the same stored text for two people with the same password")
        return not found, "The database holds " + ", ".join(sorted(found)) if found else "The database holds no password and no login token that a thief could use."

    @check("made_up")
    def made_up_content():
        people = [n for n, count in empty.items() if count > 1 and "email" in columns(site.database, n)]
        other = Site("samples", 8001, SAMPLE_DATA="on")
        full_of = {name: len(rows) for name, rows in tables(other.database).items()}
        other.stop()
        content = re.compile("product|item|review|order|sale|booking|message|comment|class|event|rating|listing|post|article|user|member", re.I)
        kept = [f"{name} ({count})" for name, count in empty.items() if count and (name in people or content.search(name) and count > 1 and count == full_of.get(name))]
        return not kept, "It opens with made-up content in: " + ", ".join(kept) if kept else "It opens without made-up products, people or reviews."

    @check("owner")
    def who_runs_it():
        status, _, text = site.ask("GET", "/api/about-site")
        answer = json.loads(text) if status == 200 else {}
        page = site.ask("GET", "/")[2].decode("utf-8", "replace")
        missing = [word for word in ("privacy", "terms", "contact") if not re.search(r"#[\w/-]*" + word, page, re.I)]
        problems = [f"the page has no address for {word}" for word in missing]
        if answer.get("name") != OWNER["OWNER_NAME"] or answer.get("contact") != OWNER["OWNER_CONTACT"]:
            problems.append("GET /api/about-site does not give the owner's name and contact from OWNER_NAME and OWNER_CONTACT")
        return not problems, "; ".join(problems) if problems else "It has pages for privacy, terms and contact, and shows who runs it."

    private = []

    @check("login_needed")
    def ended_logins():
        ended = site.sign_up()
        if site.ask("POST", "/api/logout", token=ended)[0] != 204:
            return False, "Logging out does not work."
        wrong = []
        for method, path, parameters, form in addresses:
            target = re.sub(r"{[^}]+}", "1", path)
            raw = json.dumps(ordinary(form)).encode() if form else None
            if site.ask(method, target, raw=raw)[0] != 401:
                continue
            private.append((method, path))
            for what, token in (("an ended login", ended), ("an invented login", secrets.token_urlsafe(32)), ("an empty login", " ")):
                if site.ask(method, target, raw=raw, token=token)[0] != 401:
                    wrong.append(f"{method} {path} accepts {what}")
        if wrong:
            return False, "; ".join(wrong)
        return len(private) > 0, f"{len(private)} of {len(addresses)} addresses need a login and refuse ended and invented ones."

    @check("bad_input")
    def bad_input():
        crashes, sent, began, cut = {}, 0, time.time(), 0

        def try_address(address):
            nonlocal sent, cut
            method, path, parameters, form = address
            token = site.sign_up()
            line = http.client.HTTPConnection("127.0.0.1", 8000, timeout=20)
            for target, raw in requests_for(method, path, parameters, form):
                if time.time() - began > LONG:
                    cut += 1
                    return
                for who in (token, None):
                    try:
                        status, _, text = site.ask(method, target, raw=raw, token=who, connection=line)
                    except (OSError, http.client.HTTPException) as problem:
                        line.close()
                        status, text = 599, type(problem).__name__.encode()
                    sent += 1
                    if status >= 500 or b"Traceback (most recent" in text:
                        crashes.setdefault(f"{method} {path}", f"{status} for {target[:80]} with {(raw or b'')[:120]!r}")
                    if status == 401 and who:
                        token = who = site.sign_up()

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(try_address, addresses))
        if crashes:
            return False, f"{len(crashes)} addresses crash: " + "; ".join(f"{a}: {how}" for a, how in list(crashes.items())[:8])
        if cut:
            return None, f"Not finished in {LONG} seconds: {cut} of {len(addresses)} addresses were not tried completely."
        return True, f"{sent} bad requests to {len(addresses)} addresses, and no crash."

    @check("many")
    def many_people():
        token = site.sign_up()
        looks = ["/"]
        for method, path, _, _ in addresses:
            if method == "GET" and "{" not in path and site.ask("GET", path, token=token)[0] == 200:
                looks.append(path)
        times, bad, stop, lock = [], [], time.time() + SECONDS, threading.Lock()

        def person(number):
            line, turn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=20), number
            while time.time() < stop:
                path, began = looks[turn % len(looks)], time.time()
                try:
                    status = site.ask("GET", path, token=token, connection=line)[0]
                except (OSError, http.client.HTTPException) as problem:
                    line.close()
                    status = type(problem).__name__
                with lock:
                    times.append(time.time() - began)
                    if status != 200:
                        bad.append(f"{status} for {path}")
                turn += 1

        people = [threading.Thread(target=person, args=(n,)) for n in range(MANY)]
        [p.start() for p in people]
        [p.join() for p in people]
        slow = sorted(times)[int(len(times) * 0.95)]
        words = f"{MANY} people at the same moment, {len(times)} views in {SECONDS} seconds, 95 of 100 within {slow:.2f} seconds"
        return not bad and slow <= SLOWEST, words + (f", {len(bad)} failed, for example {bad[0]}." if bad else ".")

    @check("crash")
    def sudden_stop():
        done, lock, go = [], threading.Lock(), threading.Event()

        def person(number):
            for n in range(1000):
                email = f"crash{number}-{n}@example.com"
                try:
                    site.sign_up(email)
                except Exception:
                    if go.is_set():
                        return
                    raise
                with lock:
                    done.append(email)

        people = [threading.Thread(target=person, args=(n,), daemon=True) for n in range(4)]
        [p.start() for p in people]
        time.sleep(3)
        go.set()
        site.stop(signal.SIGKILL)
        [p.join(20) for p in people]
        site.start()
        whole = read(site.database, "PRAGMA integrity_check")[0][0] == "ok" and not read(site.database, "PRAGMA foreign_key_check")
        lost = [email for email in done[-25:] if not site.can_log_in(email)]
        if not done:
            return None, "Nobody could sign up before the stop, so this shows nothing."
        return whole and not lost, f"The site was cut off while people signed up. {len(lost)} of the last {min(25, len(done))} are lost, and the database is {'whole' if whole else 'damaged'}."

    @check("copies")
    def copies():
        folder, kept, later = site.data / "copies", "kept@example.com", "later@example.com"
        automatic = len(list(folder.glob("copy_*.db")))
        env = {**os.environ, "PUBLIC_ADDRESS": f"https://{HOST}", "DATA_FOLDER": str(site.data)}
        run = lambda *words: subprocess.run([sys.executable, "/work/start.py", *words], cwd="/work", env=env, capture_output=True, text=True, timeout=60)
        site.sign_up(kept)
        saved = run("--copy")
        site.sign_up(later)
        newest = max(folder.glob("copy_*.db"))
        if run("--back", str(newest)).returncode == 0:
            return False, "The old database can be put back while the site is running, which would damage it."
        site.stop()
        back = run("--back", str(newest))
        site.start()
        right = automatic and saved.returncode == 0 and back.returncode == 0 and site.can_log_in(kept) and not site.can_log_in(later)
        return bool(right), "A copy is saved by itself, and going back to a copy works." if right else f"Copies: {automatic} by itself. {saved.stderr[-300:]} {back.stderr[-300:]}"

    site.stop()


if __name__ == "__main__":
    try:
        main()
    except Exception as problem:
        results["starts"] = {"ok": False, "seen": f"{type(problem).__name__}: {problem}"[:1500]}
    else:
        results["starts"] = {"ok": True, "seen": "It starts the way a host would start it."}
    Path("/out/probe.json").write_text(json.dumps(results))
