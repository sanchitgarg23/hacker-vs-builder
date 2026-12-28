"""Real payments with Razorpay, and practice payments. This file is supplied ready-made. Do not change it: use it like this.

In app/main.py or where the site takes payments, inside create_app, after the tables exist:

    from app.real_payments import add_real_payments
    money = add_real_payments(app, db_path, paid)

`money.mode()` is "practice" (no keys: nothing real happens), "real" (Razorpay takes the payment) or "closed" (the keys do not
fit the place where the site runs). The site asks it at every payment:

- "practice": the site's own simulated bank, with a card form and a 6-digit code. Card numbers are checked only with
  `money.practice_card(number)`: it returns "ok", "declined" or "unknown", and refuses everything in the other modes.
  The site's own code never contains a card number that works.
- "real": no card form and no code. The site saves the purchase as waiting, ends its database transaction, and then calls
      address = money.start(reference, amount, currency, title, email)
  `reference` is the site's own id of this payment as text, `amount` is in the smallest unit (paise, cents), `currency` is like
  "INR". The page then goes to `address` (location.href). Razorpay shows its own payment page. The buyer comes back to
  "/#/payment/REFERENCE", where the page asks the site's server for the state of the payment until it is no longer waiting.
  Coming back proves nothing: only `paid` does.
- "closed": answer 503 with `money.why_closed()`.

`paid(con, reference, payment_id)` is written by the site. It is called when Razorpay itself has confirmed the whole amount,
at most once for each reference, also if the buyer closed the browser. `con` is an open write transaction on the site's
database (rows are sqlite3.Row): do everything with it, do not commit, and do no slow work. It creates the order, takes the stock,
uses up codes, and marks the payment as done. If the purchase is not possible any more (sold out, cancelled, code used up),
raise HTTPException(409, "why"): everything it did is undone, `refused(con, reference, why)` is called if it was given to
add_real_payments(app, db_path, paid, refused), and the buyer gets all the money back by itself.

`money.refund(con, reference, amount, key)` sends money back. Call it inside the site's own write transaction, next to the
line that records the refund, and only for the part that was paid through Razorpay. `key` is unique for each refund, such as
"refund-17"; the same key never pays twice. It returns False if this reference was not paid through Razorpay, as with practice
payments. The money is sent within a minute; `money.refund_state(con, key)` is "waiting", "done", "problem" or None.
`money.problems(con)` lists refunds that Razorpay refused; show them to the owner, who must look in the Razorpay dashboard.

Tests have no internet: replace `ask` in this module with monkeypatch and set RAZORPAY_KEY_ID to "rzp_test_x".
If the site sets its own Content-Security-Policy in a middleware, it must leave addresses that start with /pay/ alone.
Never ask people for card data in "real" mode, and never say that a payment worked before `paid` was called.
"""
import hashlib
import html
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

API = "https://api.razorpay.com/v1"
PAYMENT_PAGE = API + "/checkout/embedded"
WORKS, DECLINED = ("4242424242424242", "5555555555554444"), "4000000000000002"
CURRENCIES = ("INR", "USD", "EUR", "GBP")  # all with 100 small units
LEAST = 100  # Razorpay takes no smaller amount
GIVE_UP = 4 * 24 * 3600  # Razorpay may confirm a payment up to 3 days late
TRY_SITE = 3600  # if the site's own code crashes for so long, the money goes back
VERSION = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
TABLES = """
CREATE TABLE IF NOT EXISTS real_payments(reference TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, order_id TEXT NOT NULL,
  amount INTEGER NOT NULL, currency TEXT NOT NULL, title TEXT NOT NULL, email TEXT NOT NULL, live INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'waiting', payment_id TEXT, paid_at REAL, asked REAL NOT NULL DEFAULT 0, version TEXT NOT NULL,
  created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS real_refunds(key TEXT PRIMARY KEY, payment_id TEXT NOT NULL, amount INTEGER NOT NULL,
  refund_id TEXT, state TEXT NOT NULL DEFAULT 'waiting', problem TEXT NOT NULL DEFAULT '', next REAL NOT NULL DEFAULT 0,
  tries INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
"""


class Refused(Exception):
    """Razorpay understood the question and said no."""


def keys():
    return os.environ.get("RAZORPAY_KEY_ID", "").strip(), os.environ.get("RAZORPAY_KEY_SECRET", "").strip()


def ask(method, path, body=None, headers=None):
    """One question to Razorpay. Raises Refused if it says no, and another error if it cannot be reached."""
    import httpx

    answer = httpx.request(method, API + path, json=body, headers=headers, auth=keys(), timeout=20)
    if answer.status_code in (400, 404, 422):
        try:
            why = answer.json()["error"]["description"]
        except (ValueError, KeyError, TypeError):
            why = f"answer {answer.status_code}"
        raise Refused(str(why)[:300])
    answer.raise_for_status()
    return answer.json()


class Money:
    def __init__(self, db_path, paid, refused):
        self.db_path, self.paid, self.refused = str(db_path), paid, refused
        self.lock, self.worker = threading.Lock(), None
        with self.db() as con:
            for command in TABLES.split(";"):
                con.execute(command)

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.db_path, timeout=20, isolation_level=None)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.execute("COMMIT")
        finally:
            if con.in_transaction:
                con.execute("ROLLBACK")
            con.close()

    # ---------- Practice or real ----------

    def mode(self):
        name, secret = keys()
        public = bool(os.environ.get("PUBLIC_ADDRESS", "").strip())
        if not name and not secret:
            return "closed" if public else "practice"
        if not secret or not name.startswith("rzp_live_" if public else "rzp_test_"):
            return "closed"
        return "real"

    def why_closed(self):
        return "This shop cannot take payments yet. The owner must set it up first. Nothing was charged."

    def practice_card(self, number):
        if self.mode() != "practice":
            return "unknown"
        number = re.sub(r"[ -]", "", str(number))
        return "ok" if number in WORKS else "declined" if number == DECLINED else "unknown"

    # ---------- Paying ----------

    def start(self, reference, amount, currency, title, email=""):
        """Make an order at Razorpay. Returns the address that the page must open."""
        if self.mode() != "real":
            raise HTTPException(503, self.why_closed())
        reference, currency = str(reference), str(currency).upper()
        if currency not in CURRENCIES:
            raise HTTPException(400, "This currency cannot be used.")
        if type(amount) is not int or amount < LEAST:
            raise HTTPException(400, "This amount is too small to be paid online.")
        with self.db() as con:
            old = con.execute("SELECT * FROM real_payments WHERE reference=?", (reference,)).fetchone()
        if old:
            if old["state"] != "waiting" or (old["amount"], old["currency"]) != (amount, currency):
                raise HTTPException(409, "This payment is already closed. Start again.")
            return f"/pay/{old['token']}"
        try:
            order = ask("POST", "/orders", {"amount": amount, "currency": currency, "receipt": secrets.token_hex(16)})
            order_id = str(order["id"])
            if order["amount"] != amount or order["currency"] != currency:
                raise ValueError("the order has another amount")
        except Exception as problem:
            print(f"Razorpay did not start a payment: {type(problem).__name__}: {problem}", flush=True)
            raise HTTPException(502, "The payment company cannot be reached. Nothing was charged. Please try again.")
        token = secrets.token_urlsafe(24)
        with self.db() as con:
            if not con.execute(
                "INSERT OR IGNORE INTO real_payments(reference,token,order_id,amount,currency,title,email,live,version,created)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)", (reference, token, order_id, amount, currency, str(title)[:200], str(email)[:200],
                                               keys()[0].startswith("rzp_live_"), VERSION, time.time())).rowcount:  # fmt: skip
                token = con.execute("SELECT token FROM real_payments WHERE reference=?", (reference,)).fetchone()[0]
        self.work()
        return f"/pay/{token}"

    def settle(self, reference):
        """Ask Razorpay what was paid for this order, and hand it to the site once. Returns the state."""
        with self.db() as con:
            row = con.execute("SELECT * FROM real_payments WHERE reference=?", (str(reference),)).fetchone()
            con.execute("UPDATE real_payments SET asked=? WHERE reference=?", (time.time(), str(reference)))
        payments = ask("GET", f"/orders/{row['order_id']}/payments")["items"]
        right = [p for p in payments if p["amount"] == row["amount"] and p["currency"] == row["currency"]]
        for payment in right:
            if payment["status"] == "authorized":  # the bank said yes, and the money must still be taken
                try:
                    payment.update(ask("POST", f"/payments/{payment['id']}/capture", {"amount": row["amount"], "currency": row["currency"]}))
                except Refused:
                    pass  # taken in the meantime, or given back. The next look shows it
        for payment in (p for p in right if p["status"] == "captured"):
            self.deliver(row["reference"], str(payment["id"]))
        with self.db() as con:
            return con.execute("SELECT state FROM real_payments WHERE reference=?", (row["reference"],)).fetchone()[0]

    def deliver(self, reference, payment_id):
        """Everything in here happens together or not at all, so a crash can neither lose a purchase nor make two."""
        refusal = None
        with self.db() as con:
            row = con.execute("SELECT * FROM real_payments WHERE reference=?", (reference,)).fetchone()
            if row["payment_id"] == payment_id and row["state"] != "waiting":
                return
            if row["state"] not in ("waiting", "expired"):  # paid a second time for the same thing
                self.send_back(con, "again-" + payment_id, payment_id, row["amount"])
                return
            first = row["paid_at"] or time.time()
            con.execute("UPDATE real_payments SET payment_id=?, paid_at=? WHERE reference=?", (payment_id, first, reference))
            con.execute("SAVEPOINT purchase")
            try:
                self.paid(con, reference, payment_id)
                con.execute("UPDATE real_payments SET state='done' WHERE reference=?", (reference,))
            except HTTPException as problem:
                refusal = str(problem.detail)
            except Exception as problem:
                print(f"The site could not finish payment {payment_id}: {type(problem).__name__}: {problem}", flush=True)
                if time.time() - first > TRY_SITE:
                    refusal = "The shop had a technical problem."
                else:
                    con.execute("ROLLBACK TO purchase")
            if refusal is not None:
                con.execute("ROLLBACK TO purchase")
                con.execute("UPDATE real_payments SET state='refused' WHERE reference=?", (reference,))
                self.send_back(con, "refused-" + payment_id, payment_id, row["amount"])
        if refusal is not None and self.refused:
            try:
                with self.db() as con:
                    self.refused(con, reference, refusal)
            except Exception as problem:  # the money goes back in any case
                print(f"The site could not record a refused payment: {type(problem).__name__}: {problem}", flush=True)
        self.work()

    # ---------- Giving money back ----------

    def send_back(self, con, key, payment_id, amount):
        con.execute("INSERT OR IGNORE INTO real_refunds(key,payment_id,amount,created) VALUES(?,?,?,?)", (key, payment_id, amount, time.time()))

    def refund(self, con, reference, amount, key):
        row = con.execute("SELECT * FROM real_payments WHERE reference=?", (str(reference),)).fetchone()
        if not row:
            return False
        key = "site-" + str(key)
        known = con.execute("SELECT * FROM real_refunds WHERE key=?", (key,)).fetchone()
        if known:
            if (known["payment_id"], known["amount"]) != (row["payment_id"], amount):
                raise ValueError("This refund key was used for another refund.")
            return True
        back = con.execute("SELECT COALESCE(SUM(amount),0) FROM real_refunds WHERE payment_id=?", (row["payment_id"],)).fetchone()[0]
        if row["state"] != "done" or type(amount) is not int or not 0 < amount <= row["amount"] - back:
            raise ValueError("More would go back than was paid.")
        self.send_back(con, key, row["payment_id"], amount)
        self.work()
        return True

    def refund_state(self, con, key):
        row = con.execute("SELECT state FROM real_refunds WHERE key=?", ("site-" + str(key),)).fetchone()
        return ("waiting" if row[0] == "sent" else row[0]) if row else None

    def problems(self, con):
        return [dict(r) for r in con.execute("SELECT payment_id, amount, problem, created FROM real_refunds WHERE state='problem' ORDER BY created")]

    def send_refund(self, row):
        """Razorpay knows each refund by our key, so asking again after a lost answer does not pay twice."""
        state, refund_id, problem = "waiting", row["refund_id"], ""
        try:
            if refund_id:
                answer = ask("GET", f"/refunds/{refund_id}")
            else:
                name = hashlib.sha256(row["key"].encode()).hexdigest()[:40]
                answer = ask("POST", f"/payments/{row['payment_id']}/refund", {"amount": row["amount"]}, {"X-Refund-Idempotency": name})
            refund_id = str(answer["id"])
            state = {"processed": "done", "failed": "problem"}.get(answer["status"], "sent")
            problem = "Razorpay could not send it." if state == "problem" else ""
        except Refused as no:
            state, problem = "problem", str(no)
        except Exception as trouble:
            print(f"A refund waits: {type(trouble).__name__}: {trouble}", flush=True)
        wait = min(3600, 30 * 2 ** min(row["tries"], 7))
        with self.db() as con:
            con.execute("UPDATE real_refunds SET state=?, refund_id=?, problem=?, tries=tries+1, next=? WHERE key=?",
                        (state, refund_id, problem, time.time() + wait, row["key"]))  # fmt: skip

    # ---------- In the background ----------

    def round(self):
        """Look at every open payment and refund whose time has come."""
        now = time.time()
        with self.db() as con:
            con.execute("UPDATE real_payments SET state='expired' WHERE state='waiting' AND payment_id IS NULL AND created<?", (now - GIVE_UP,))
            payments = [r for r in con.execute("SELECT * FROM real_payments WHERE state='waiting'")
                        if now - r["asked"] >= (20 if now - r["created"] < 900 else 120 if now - r["created"] < 7200 else 900)]  # fmt: skip
            refunds = con.execute("SELECT * FROM real_refunds WHERE state IN ('waiting','sent') AND next<=?", (now,)).fetchall()
        for row in payments:
            try:
                self.settle(row["reference"])
            except Exception as problem:
                print(f"Razorpay could not be asked: {type(problem).__name__}: {problem}", flush=True)
        for row in refunds:
            self.send_refund(row)

    def work(self):
        """Start looking after open payments, once. Without keys there is nothing to look after."""
        with self.lock:
            if self.worker or self.mode() != "real":
                return
            self.worker = threading.Thread(target=self.keep_looking, daemon=True)
            self.worker.start()

    def keep_looking(self):
        while True:
            try:
                self.round()
            except Exception as problem:  # such as a busy database
                print(f"Looking after payments failed: {type(problem).__name__}: {problem}", flush=True)
            time.sleep(10)


def add_real_payments(app, db_path, paid, refused=None):
    money = Money(db_path, paid, refused)

    def find(token):
        with money.db() as con:
            row = con.execute("SELECT * FROM real_payments WHERE token=?", (token,)).fetchone()
        return row or None

    @app.get("/pay/{token}", include_in_schema=False)
    def payment_page(token: str, request: Request):
        """A page of ours that sends the buyer on to Razorpay's own page. No card data ever comes to this server."""
        row = find(token)
        if not row or row["state"] != "waiting" or money.mode() != "real":
            return RedirectResponse(f"/#/payment/{row['reference']}" if row else "/", 303)
        back, nonce = f"{request.base_url}pay/{token}/back", secrets.token_urlsafe(16)
        fields = {"key_id": keys()[0], "order_id": row["order_id"], "amount": row["amount"], "currency": row["currency"],
                  "name": os.environ.get("OWNER_NAME", "").strip() or "Shop", "description": row["title"],
                  "prefill[email]": row["email"], "callback_url": back, "cancel_url": back}  # fmt: skip
        hidden = "".join(f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(str(v))}">' for k, v in fields.items() if v != "")
        page = (f'<!doctype html><html lang="en"><meta name="viewport" content="width=device-width"><title>Payment</title>'
                f'<body style="font:18px system-ui;max-width:26em;margin:15vh auto;padding:0 20px"><h1>Going to the payment</h1>'
                f'<p>{html.escape(row["currency"])} {row["amount"] / 100:.2f}, paid safely at Razorpay. This shop never sees your card.</p>'
                f'<form id="go" method="post" action="{PAYMENT_PAGE}">{hidden}<button style="font:inherit;padding:12px 20px">Go on</button></form>'
                f'<script nonce="{nonce}">document.getElementById("go").submit()</script></body></html>')  # fmt: skip
        rules = (f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; base-uri 'none'; frame-ancestors 'none'; "
                 "form-action https://api.razorpay.com https://*.razorpay.com")  # fmt: skip
        return HTMLResponse(page, headers={"Content-Security-Policy": rules, "Cache-Control": "no-store", "Referrer-Policy": "origin"})

    def come_back(token: str):
        """The buyer is back. What the browser brings along is not believed: Razorpay itself is asked."""
        row = find(token)
        if not row:
            return RedirectResponse("/", 303)
        if row["state"] == "waiting" and time.time() - row["asked"] > 2:
            try:
                money.settle(row["reference"])
            except Exception as problem:
                print(f"Razorpay could not be asked: {type(problem).__name__}: {problem}", flush=True)
        return RedirectResponse(f"/#/payment/{row['reference']}", 303)

    app.add_api_route("/pay/{token}/back", come_back, methods=["GET", "POST"], include_in_schema=False)
    money.work()
    return money


def tried(database):
    """Was a purchase completed with Razorpay's test keys, with this version of the file? For the check before opening."""
    try:
        con = sqlite3.connect(f"{Path(database).resolve().as_uri()}?mode=ro", uri=True)
        try:
            return bool(con.execute("SELECT 1 FROM real_payments WHERE live=0 AND state='done' AND version=?", (VERSION,)).fetchone())
        finally:
            con.close()
    except sqlite3.Error:
        return False
