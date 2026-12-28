"""Protection around the whole site. This file is supplied ready-made, and start.py puts it around every site.

It works before the site's own code: request limits, a size limit, safe headers and, when the site is open for everybody,
only its own address and only HTTPS. It also saves copies of the database.
"""
import ipaddress
import json
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

BIGGEST_REQUEST = 8 * 1024 * 1024
PER_MINUTE = 600  # requests from one visitor
LOGIN_WINDOW, PER_LOGIN_WINDOW = 10 * 60, 30  # tries from one visitor to log in, sign up or reset a password
LOGIN_WORDS = re.compile(r"login|signin|signup|register|reset|password|forgot|verify", re.I)
MOST_VISITORS = 50_000  # remembered at the same time
KEEP_COPIES, HOURS_BETWEEN = 14, 24
POLICY = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
          "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")  # fmt: skip


class TooBig(Exception):
    pass


class Counter:
    """How often each visitor came in the current window of time."""

    def __init__(self, most, seconds):
        self.most, self.seconds, self.seen, self.lock = most, seconds, OrderedDict(), threading.Lock()

    def full(self, visitor):
        now = time.monotonic()
        with self.lock:
            began, times = self.seen.pop(visitor, (now, 0))
            if now - began >= self.seconds:
                began, times = now, 0
            self.seen[visitor] = (began, times + 1)
            while len(self.seen) > MOST_VISITORS:
                self.seen.popitem(last=False)
            return times >= self.most


def visitor_of(address):
    """One home or office usually has a whole IPv6 network, so that counts as one visitor."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return "unknown"
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)


class Guard:
    def __init__(self, app, address=""):
        self.app = app
        self.public = urlsplit(address).netloc.lower() if address else ""
        self.all, self.logins = Counter(PER_MINUTE, 60), Counter(PER_LOGIN_WINDOW, LOGIN_WINDOW)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        headers = {}
        for name, value in scope["headers"]:
            headers[name.decode("latin-1").lower()] = value.decode("latin-1")
        if scope["type"] != "http":  # a websocket
            if self.public and headers.get("host", "").lower() != self.public:
                return await send({"type": "websocket.close", "code": 1008})
            return await self.app(scope, receive, send)
        path, started = scope["path"], False

        async def safe_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                message = {**message, "headers": self.with_headers(message.get("headers", []), path)}
            await send(message)

        async def refuse(status, text, *more):
            body = json.dumps({"detail": text}).encode()
            await safe_send({"type": "http.response.start", "status": status, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *more]})  # fmt: skip
            await safe_send({"type": "http.response.body", "body": body})

        if path == "/healthz":
            return await refuse(200, "ok")
        address = (scope.get("client") or ("", 0))[0]
        if self.public:
            if headers.get("host", "").lower() != self.public:
                return await refuse(421, "This site has another address.")
            # The host's own proxy adds the last entry. Everything before it could be invented by the visitor.
            address = headers.get("x-forwarded-for", address).split(",")[-1].strip()
            if headers.get("x-forwarded-proto", "https").split(",")[-1].strip().lower() != "https":
                target = f"https://{self.public}{scope.get('raw_path', path.encode()).decode('latin-1')}"
                return await refuse(308, "Use HTTPS.", (b"location", target.encode("latin-1")))
            if path.rstrip("/") in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
                return await refuse(404, "Not Found")
            scope = {**scope, "scheme": "https", "client": (address, 0), "server": (self.public.split(":")[0], 443)}
        visitor = visitor_of(address)
        if self.all.full(visitor):
            return await refuse(429, "Too many requests. Wait a minute.", (b"retry-after", b"60"))
        if scope["method"] not in ("GET", "HEAD", "OPTIONS") and LOGIN_WORDS.search(path) and self.logins.full(visitor):
            return await refuse(429, "Too many tries. Wait 10 minutes.", (b"retry-after", str(LOGIN_WINDOW).encode()))
        size = headers.get("content-length", "0")
        if not size.isdigit() or int(size) > BIGGEST_REQUEST:
            return await refuse(413, "This is too big.", (b"connection", b"close"))
        read = 0

        async def safe_receive():
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            if read > BIGGEST_REQUEST:
                raise TooBig
            return message

        try:
            await self.app(scope, safe_receive, safe_send)
        except TooBig:
            if not started:
                await refuse(413, "This is too big.", (b"connection", b"close"))

    def with_headers(self, headers, path):
        there = {name.lower() for name, _ in headers}
        wanted = {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "same-origin",
                  "permissions-policy": "camera=(), microphone=(), geolocation=()"}  # fmt: skip
        if self.public or not path.startswith(("/docs", "/redoc")):
            wanted["content-security-policy"] = POLICY
        if path.startswith(("/api/", "/auth/")):
            wanted["cache-control"] = "no-store"
        if self.public:
            wanted["strict-transport-security"] = "max-age=31536000"
        return [*headers, *((n.encode(), v.encode()) for n, v in wanted.items() if n.encode() not in there)]


# ---------- Practice payments ----------


SUPPLIED = "real_payments.py"  # it knows the practice cards too, but refuses them as soon as the site is open for everybody


def practice_payments(app):
    """Files in which the site itself takes the practice cards. Anybody could buy with them without paying."""
    return [file.name for file in sorted(Path(app).rglob("*.py")) if file.name != SUPPLIED
            and "4242424242424242" in re.sub(r"[ _\-]", "", file.read_text(errors="replace"))]  # fmt: skip


def payments(app):
    """How the site takes payments: "practice", "razorpay" or "none"."""
    if practice_payments(app):
        return "practice"
    used = any("real_payments" in file.read_text(errors="replace") for file in Path(app).rglob("*.py") if file.name != SUPPLIED)
    return "razorpay" if used else "none"


# ---------- Copies of the database ----------


def healthy(database):
    con = sqlite3.connect(f"{Path(database).resolve().as_uri()}?mode=ro", uri=True)
    try:
        return con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.DatabaseError:
        return False
    finally:
        con.close()


def save_copy(database, folder):
    """A complete copy, also while people use the site. Only the newest copies are kept."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"copy_{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    unfinished = target.with_suffix(".unfinished")
    source, copy = sqlite3.connect(database, timeout=30), sqlite3.connect(unfinished)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    if not healthy(unfinished):
        raise RuntimeError("The copy of the database is damaged.")
    unfinished.replace(target)
    for old in sorted(folder.glob("copy_*.db"))[:-KEEP_COPIES]:
        old.unlink()
    return target


def keep_copies(database, folder):
    """Save a copy at the start and then once a day."""

    def work():
        while True:
            try:
                newest = max((f.stat().st_mtime for f in Path(folder).glob("copy_*.db")), default=0)
                if time.time() - newest > HOURS_BETWEEN * 3600:
                    save_copy(database, folder)
            except Exception as problem:
                print(f"The daily copy of the database failed: {problem}", flush=True)
            time.sleep(600)

    threading.Thread(target=work, daemon=True).start()


def bring_back(copy, database):
    """Go back to a saved copy. What is there now is kept next to it."""
    copy, database = Path(copy), Path(database)
    if not copy.is_file() or not healthy(copy):
        raise RuntimeError(f"{copy} is missing or is not a healthy database.")
    aside = database.parent / f"before_{datetime.now():%Y%m%d-%H%M%S-%f}"
    aside.mkdir(parents=True)
    fresh = aside / "fresh.db"
    fresh.write_bytes(copy.read_bytes())
    for file in database.parent.glob(database.name + "*"):  # with SQLite's own extra files
        file.replace(aside / file.name)
    fresh.replace(database)
    return aside
