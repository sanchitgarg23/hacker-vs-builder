"""Login with Google (site_parts/google_login.py), with a stand-in for Google. No internet."""
import base64
import importlib.util
import json
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("google_login", ROOT / "site_parts/google_login.py")
google = importlib.util.module_from_spec(spec)
spec.loader.exec_module(google)


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "my-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "my-secret")
    app, seen, changes = FastAPI(), [], {}

    def log_in(google_id, email):
        if email == "blocked@example.com":
            raise HTTPException(403, "This account has been blocked.")
        seen.append((google_id, email))
        return "session-token"

    google.add_google_login(app, log_in)
    client = TestClient(app, follow_redirects=False)

    def ask_google(fields):
        client.sent = fields
        claims = {"iss": "https://accounts.google.com", "aud": "my-client", "sub": "123", "email": "Me@Example.com",
                  "email_verified": True, "exp": time.time() + 60, "nonce": client.question["nonce"], **changes}  # fmt: skip
        return "x." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".x"

    monkeypatch.setattr(google, "ask_google", ask_google)

    def start():
        there = client.get("/auth/google")
        assert there.status_code == 303 and there.headers["location"].startswith("https://accounts.google.com/")
        client.question = {k: v[0] for k, v in parse_qs(urlparse(there.headers["location"]).query).items()}
        return client.question["state"]

    def come_back(**query):
        answer = client.get("/auth/google/callback", params=query)
        assert (answer.status_code, answer.headers["location"]) == (303, "/#google")
        return client.post("/api/google/finish")

    client.start, client.come_back, client.seen, client.changes = start, come_back, seen, changes
    return client


def test_a_person_is_logged_in_once(site):
    done = site.come_back(state=site.start(), code="abc")
    assert (done.status_code, done.json(), site.seen) == (200, {"token": "session-token"}, [("123", "me@example.com")])
    assert site.sent["redirect_uri"] == site.question["redirect_uri"] == "http://testserver/auth/google/callback"
    assert "my-secret" not in str(site.question)
    assert site.post("/api/google/finish").status_code == 400


def test_a_state_from_somebody_else_is_refused(site):
    site.start()
    assert site.come_back(state="other", code="abc").status_code == 400
    state = site.start()
    site.cookies.clear()  # another browser
    assert site.come_back(state=state, code="abc").status_code == 400
    assert site.come_back(state="", code="abc").status_code == 400
    assert site.seen == []


def test_an_answer_works_once(site):
    state = site.start()
    cookie = site.cookies["google_login"]
    assert site.come_back(state=state, code="abc").status_code == 200
    site.cookies.clear()
    site.cookies.set("google_login", cookie)
    assert site.come_back(state=state, code="abc").status_code == 400
    assert len(site.seen) == 1


@pytest.mark.parametrize("change", [{"aud": "other-site"}, {"iss": "https://evil.example"}, {"exp": 1}, {"nonce": "old"}, {"email_verified": False}])
def test_a_wrong_token_is_refused(site, change):
    site.changes.update(change)
    assert site.come_back(state=site.start(), code="abc").status_code in (403, 502)
    assert site.seen == []


def test_problems_are_explained(site, monkeypatch):
    assert "cancelled" in site.come_back(state=site.start(), error="access_denied").json()["detail"]
    site.changes["email"] = "blocked@example.com"
    blocked = site.come_back(state=site.start(), code="abc")
    assert (blocked.status_code, blocked.json()["detail"]) == (403, "This account has been blocked.")

    def no_network(fields):
        raise OSError("no network")

    state = site.start()
    monkeypatch.setattr(google, "ask_google", no_network)
    assert site.come_back(state=state, code="abc").status_code == 502


def test_without_settings_the_button_says_so(site, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET")
    assert site.get("/auth/google").headers["location"] == "/#google"
    answer = site.post("/api/google/finish")
    assert answer.status_code == 503 and "not set up" in answer.json()["detail"]
    assert site.get("/auth/google/logo.svg").headers["content-type"] == "image/svg+xml"
