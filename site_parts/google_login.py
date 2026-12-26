"""Login with Google. This file is supplied ready-made with every site. Do not change it: use it like this.

In app/main.py, inside create_app:

    from app.google_login import add_google_login
    add_google_login(app, log_in)

`log_in(google_id, email)` is written by the site. Google has already checked both. It returns the token of a new session:
- An account with this google_id: log in to it, also if its email address is different now.
- No such account, but one with this email address: Google has proved who owns the address, and the site never checked it
  itself. So save the google_id in that account, remove its password, end all its old sessions, and log in to it.
- Neither: make a new account without a password. Nobody may ever log in to it with a password, also not an empty one.
- A blocked account: raise HTTPException(403, "...").
It runs in one database transaction. google_id is a text and is unique.

In the page:

- Near logging in and signing up, a link that looks like a button:
  <a href="/auth/google"><img src="/auth/google/logo.svg" alt="" width="20" height="20"> Continue with Google</a>
  White background, border #747775, text #1f1f1f, at least 44 pixels high.
- When the page loads and location.hash is "#google": remove the hash with history.replaceState, then
  POST /api/google/finish (no body). Status 200 gives {"token": "..."}: go on exactly as after /api/login.
  Any other status gives {"detail": "..."}: show that text next to the Google button.

The button is always there. If the owner has not set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET yet, a click leads back to
the page with a text that says so. Tests can call log_in only through the site, so test that /auth/google answers 303.
"""
import base64
import hmac
import json
import os
import secrets
import threading
import time
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

LOGIN_PAGE = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ADDRESS = "https://oauth2.googleapis.com/token"
COOKIE = "google_login"
SECONDS = 10 * 60
MOST_WAITING = 1000
NOT_SET_UP = (
    "Google login is not set up yet. The owner must add a Google client ID and client secret "
    "under Site settings and open the site again."
)
LOGO = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
    '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>'
    '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>'
    '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>'
    '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>'
    "</svg>"
)


def ask_google(fields):
    """Exchange the one-time code from the browser for Google's answer about the person."""
    import httpx

    answer = httpx.post(TOKEN_ADDRESS, data=fields, timeout=10)
    if answer.status_code != 200:
        raise ValueError(f"Google answered {answer.status_code}")
    return answer.json()["id_token"]


def read_person(id_token, client_id, nonce):
    """The claims in the token. It came straight from Google over HTTPS, so its signature needs no check."""
    part = id_token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    if claims["iss"] not in ("https://accounts.google.com", "accounts.google.com") or claims["aud"] != client_id:
        raise ValueError("The token is not for this site")
    if claims["exp"] < time.time() or not hmac.compare_digest(str(claims["nonce"]), nonce):
        raise ValueError("The token is old")
    if claims.get("email_verified") not in (True, "true"):
        raise HTTPException(403, "Google has not confirmed the email address of this account.")
    return str(claims["sub"]), str(claims["email"]).lower()


def add_google_login(app, log_in):
    waiting, lock = {}, threading.Lock()  # what each browser is doing, by the secret in its cookie

    def keep(response, **entry):
        """Remember this under a new secret that only this browser has."""
        secret, now = secrets.token_urlsafe(32), time.time()
        with lock:
            for old in [k for k, v in waiting.items() if v["until"] < now]:
                del waiting[old]
            while len(waiting) >= MOST_WAITING:
                del waiting[next(iter(waiting))]
            waiting[secret] = {**entry, "until": now + SECONDS}
        response.set_cookie(COOKIE, secret, max_age=SECONDS, httponly=True, samesite="lax", path="/")
        return response

    def take(request):
        with lock:
            entry = waiting.pop(request.cookies.get(COOKIE, ""), None)
        return entry if entry and entry["until"] > time.time() else {}

    def back(**entry):
        return keep(RedirectResponse("/#google", 303), **entry)

    @app.get("/auth/google/logo.svg", include_in_schema=False)
    def google_logo():
        return Response(LOGO, media_type="image/svg+xml")

    @app.get("/auth/google", include_in_schema=False)
    def google_start(request: Request):
        client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        if not client_id or not os.environ.get("GOOGLE_CLIENT_SECRET", "").strip():
            return back(problem=(503, NOT_SET_UP))
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        address = str(request.base_url) + "auth/google/callback"
        question = urlencode({"client_id": client_id, "redirect_uri": address, "response_type": "code",
                              "scope": "openid email", "state": state, "nonce": nonce, "prompt": "select_account"})  # fmt: skip
        return keep(RedirectResponse(f"{LOGIN_PAGE}?{question}", 303), state=state, nonce=nonce, address=address)

    @app.get("/auth/google/callback", include_in_schema=False)
    def google_callback(request: Request, state: str = "", code: str = "", error: str = ""):
        entry = take(request)
        if not entry.get("state") or not hmac.compare_digest(entry["state"].encode(), state.encode()):
            return back(problem=(400, "This Google login is too old. Please try again."))
        if error or not code:
            return back(problem=(400, "The Google login was cancelled."))
        client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        try:
            id_token = ask_google({"code": code, "client_id": client_id, "redirect_uri": entry["address"],
                                   "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", "").strip(),
                                   "grant_type": "authorization_code"})  # fmt: skip
            token = log_in(*read_person(id_token, client_id, entry["nonce"]))
        except HTTPException as refusal:
            return back(problem=(refusal.status_code, str(refusal.detail)))
        except Exception as reason:  # no network, a wrong secret, or an answer that cannot be read
            print(f"Google login failed: {type(reason).__name__}: {reason}", flush=True)
            return back(problem=(502, "Google could not confirm this login. Please try again."))
        return back(token=token)

    @app.post("/api/google/finish", include_in_schema=False)
    def google_finish(request: Request):
        entry = take(request)
        if entry.get("token"):
            answer = JSONResponse({"token": entry["token"]})
        else:
            status, detail = entry.get("problem", (400, "This Google login is too old. Please try again."))
            answer = JSONResponse({"detail": detail}, status)
        answer.delete_cookie(COOKIE, path="/")
        return answer
