"""The supplied Razorpay part, against a pretend Razorpay. Nothing here talks to the internet and no money moves."""
import shutil
import sqlite3
import subprocess
import sys
import os
import threading
import time
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site_parts"))
import guard  # noqa: E402
import real_payments as part  # noqa: E402

import ready  # noqa: E402
import run  # noqa: E402


class Razorpay:
    """Remembers orders, payments and refunds like the real one, and can be broken."""

    def __init__(self):
        self.orders, self.refunds, self.by_key, self.asked = {}, {}, {}, []
        self.offline = self.lose_answer = False
        self.refund_status = "processed"

    def pay(self, order_id, status="captured", amount=None, currency="INR"):
        payments = self.orders[order_id]["payments"]
        payments.append({"id": f"pay_{order_id}_{len(payments)}", "status": status, "currency": currency, "amount": amount or self.orders[order_id]["amount"]})

    def ask(self, method, path, body=None, headers=None):
        self.asked.append((method, path))
        if self.offline:
            raise OSError("no internet")
        parts = path.strip("/").split("/")
        if (method, path) == ("POST", "/orders"):
            order = {"id": f"order_{len(self.orders)}", "amount": body["amount"], "currency": body["currency"], "payments": []}
            self.orders[order["id"]] = order
            return order
        if parts[0] == "orders":
            return {"items": [dict(p) for p in self.orders[parts[1]]["payments"]]}
        if parts[-1] == "capture":
            payment = next(p for o in self.orders.values() for p in o["payments"] if p["id"] == parts[1])
            payment["status"] = "captured"
            return dict(payment)
        if parts[-1] == "refund":
            key = headers["X-Refund-Idempotency"]
            assert 10 <= len(key) and key.isalnum()
            if key not in self.by_key:
                self.by_key[key] = f"rfnd_{len(self.refunds)}"
                self.refunds[self.by_key[key]] = {"id": self.by_key[key], "payment": parts[1], "amount": body["amount"]}
            if self.lose_answer:
                self.lose_answer = False
                raise OSError("the answer was lost")
            return {**self.refunds[self.by_key[key]], "status": self.refund_status}
        if parts[0] == "refunds":
            return {**self.refunds[parts[1]], "status": self.refund_status}
        raise AssertionError(path)


class Shop:
    """A site with 1 thing to sell. Its `paid` is what the Builder has to write."""

    def __init__(self, path):
        self.path, self.crash, self.said = str(path), False, []
        with sqlite3.connect(self.path) as con:
            con.executescript("CREATE TABLE stock(n INTEGER CHECK(n>=0)); INSERT INTO stock VALUES(1); CREATE TABLE sales(reference TEXT, payment TEXT);")
        self.app = FastAPI()
        self.money = part.add_real_payments(self.app, self.path, self.paid, lambda con, reference, why: self.said.append((reference, why)))
        self.client = TestClient(self.app, follow_redirects=False)

    def paid(self, con, reference, payment_id):
        con.execute("INSERT INTO sales VALUES(?,?)", (reference, payment_id))
        if self.crash:
            raise RuntimeError("a bug in the shop")
        if not con.execute("SELECT n FROM stock").fetchone()["n"]:
            raise HTTPException(409, "Sold out.")
        con.execute("UPDATE stock SET n=n-1")

    def rows(self, question):
        with sqlite3.connect(self.path) as con:
            return con.execute(question).fetchall()


@pytest.fixture
def bank(monkeypatch):
    bank = Razorpay()
    monkeypatch.setattr(part, "ask", bank.ask)
    monkeypatch.setattr(part.Money, "work", lambda self: None)  # the tests make each round themselves
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "made-up")
    monkeypatch.delenv("PUBLIC_ADDRESS", raising=False)
    return bank


@pytest.fixture
def shop(bank, tmp_path):
    return Shop(tmp_path / "site.db")


def later(monkeypatch, seconds):
    now = time.time()
    monkeypatch.setattr(part.time, "time", lambda: now + seconds)


def test_a_purchase_from_the_page_to_the_order(shop, bank):
    address = shop.money.start(1, 50_000, "INR", "Mug <b>", "a@example.com")
    page = shop.client.get(address)
    assert page.status_code == 200 and part.PAYMENT_PAGE in page.text and 'value="order_0"' in page.text
    assert "made-up" not in page.text and "Mug <b>" not in page.text and "api.razorpay.com" in page.headers["content-security-policy"]
    assert shop.money.start(1, 50_000, "INR", "Mug", "") == address and len(bank.orders) == 1
    bank.pay("order_0")
    back = shop.client.post(address + "/back", data={"razorpay_payment_id": "x"})
    assert back.status_code == 303 and back.headers["location"] == "/#/payment/1"
    assert shop.rows("SELECT * FROM sales") == [("1", "pay_order_0_0")] and shop.rows("SELECT n FROM stock") == [(0,)]
    assert shop.client.get(address).status_code == 303, "a closed payment cannot be paid again"
    assert part.tried(shop.path)


def test_coming_back_alone_proves_nothing(shop, bank):
    address = shop.money.start(1, 50_000, "INR", "Mug")
    forged = {"razorpay_payment_id": "pay_1", "razorpay_order_id": "order_0", "razorpay_signature": "0" * 64}
    assert shop.client.post(address + "/back", data=forged).status_code == 303
    for status, amount, currency in (("failed", None, "INR"), ("created", None, "INR"), ("refunded", None, "INR"), ("captured", 100, "INR"), ("captured", None, "USD")):
        bank.pay("order_0", status, amount, currency)
    assert shop.money.settle("1") == "waiting" and shop.rows("SELECT * FROM sales") == [] and not part.tried(shop.path)


def test_a_closed_browser_loses_nothing(shop, bank, monkeypatch):
    shop.money.start(1, 50_000, "INR", "Mug")
    bank.pay("order_0", "authorized")  # a late bank: the money must still be taken
    later(monkeypatch, 60)
    shop.money.round()
    assert len(shop.rows("SELECT * FROM sales")) == 1 and bank.orders["order_0"]["payments"][0]["status"] == "captured"


def test_many_confirmations_make_one_order(shop, bank):
    shop.money.start(1, 50_000, "INR", "Mug")
    bank.pay("order_0")
    several = [threading.Thread(target=shop.money.settle, args=("1",)) for _ in range(8)]
    [t.start() for t in several]
    [t.join() for t in several]
    assert len(shop.rows("SELECT * FROM sales")) == 1 and shop.rows("SELECT * FROM real_refunds") == []


def test_two_buyers_of_the_last_one_and_the_second_gets_the_money_back(shop, bank):
    for reference in (1, 2):
        shop.money.start(reference, 50_000, "INR", "Mug")
        bank.pay(f"order_{reference - 1}")
    assert [shop.money.settle("1"), shop.money.settle("2")] == ["done", "refused"]
    assert len(shop.rows("SELECT * FROM sales")) == 1 and shop.said == [("2", "Sold out.")]
    shop.money.round()
    shop.money.round()
    assert [(r["payment"], r["amount"]) for r in bank.refunds.values()] == [("pay_order_1_0", 50_000)]


def test_paying_twice_for_one_thing_gives_the_second_payment_back(shop, bank):
    shop.money.start(1, 50_000, "INR", "Mug")
    bank.pay("order_0")
    bank.pay("order_0")
    shop.money.settle("1")
    shop.money.round()
    assert len(shop.rows("SELECT * FROM sales")) == 1 and [r["payment"] for r in bank.refunds.values()] == ["pay_order_0_1"]


def test_a_crash_of_the_shop_is_tried_again_and_then_paid_back(shop, bank, monkeypatch):
    shop.money.start(1, 50_000, "INR", "Mug")
    bank.pay("order_0")
    shop.crash = True
    assert shop.money.settle("1") == "waiting" and shop.rows("SELECT * FROM sales") == []
    shop.crash = False
    assert shop.money.settle("1") == "done" and len(shop.rows("SELECT * FROM sales")) == 1
    shop.crash = True
    shop.money.start(2, 50_000, "INR", "Mug")
    bank.pay("order_1")
    shop.money.settle("2")
    later(monkeypatch, part.TRY_SITE + 60)
    assert shop.money.settle("2") == "refused"
    shop.money.round()
    assert [r["payment"] for r in bank.refunds.values()] == ["pay_order_1_0"]


def bought(shop, bank):
    shop.money.start(1, 50_000, "INR", "Mug")
    bank.pay("order_0")
    shop.money.settle("1")


def test_refunds_are_sent_once_and_never_more_than_was_paid(shop, bank, monkeypatch):
    bought(shop, bank)
    with shop.money.db() as con:
        assert shop.money.refund(con, 1, 20_000, "r1") and shop.money.refund(con, 1, 20_000, "r1")
        for amount, key in ((30_001, "r2"), (0, "r3"), (-5, "r4"), (10_000, "r1")):
            with pytest.raises(ValueError):
                shop.money.refund(con, 1, amount, key)
        assert shop.money.refund(con, "practice", 100, "r5") is False
    bank.lose_answer = True  # Razorpay did it, but we did not hear so
    shop.money.round()
    with shop.money.db() as con:
        assert shop.money.refund_state(con, "r1") == "waiting"
    later(monkeypatch, 4000)
    shop.money.round()
    with shop.money.db() as con:
        assert shop.money.refund_state(con, "r1") == "done" and shop.money.refund_state(con, "other") is None
    assert [r["amount"] for r in bank.refunds.values()] == [20_000]


def test_a_refund_that_is_undone_with_its_transaction_is_not_sent(shop, bank):
    bought(shop, bank)
    with pytest.raises(RuntimeError):
        with shop.money.db() as con:
            shop.money.refund(con, 1, 20_000, "r1")
            raise RuntimeError
    shop.money.round()
    assert not bank.refunds


def test_a_refused_refund_is_shown_to_the_owner(shop, bank, monkeypatch):
    bought(shop, bank)
    with shop.money.db() as con:
        shop.money.refund(con, 1, 20_000, "r1")
    bank.refund_status = "pending"
    shop.money.round()
    bank.refund_status = "failed"
    later(monkeypatch, 4000)
    shop.money.round()
    with shop.money.db() as con:
        assert shop.money.refund_state(con, "r1") == "problem" and shop.money.problems(con)[0]["amount"] == 20_000


def test_no_internet_charges_nothing(shop, bank):
    bank.offline = True
    with pytest.raises(HTTPException) as problem:
        shop.money.start(1, 50_000, "INR", "Mug")
    assert problem.value.status_code == 502 and shop.rows("SELECT * FROM real_payments") == []


def test_practice_cards_work_only_in_practice(shop, monkeypatch):
    def at(key, secret, public):
        for name, value in (("RAZORPAY_KEY_ID", key), ("RAZORPAY_KEY_SECRET", secret), ("PUBLIC_ADDRESS", public)):
            monkeypatch.setenv(name, value)
        return shop.money.mode(), shop.money.practice_card("4242 4242 4242 4242")

    web = "https://shop.example"
    assert at("", "", "") == ("practice", "ok")
    assert shop.money.practice_card("4000000000000002") == "declined" and shop.money.practice_card("1234") == "unknown"
    assert at("rzp_test_x", "s", "") == ("real", "unknown") and at("rzp_live_x", "s", web) == ("real", "unknown")
    for wrong in (("", "", web), ("rzp_test_x", "s", web), ("rzp_live_x", "s", ""), ("rzp_live_x", "", web), ("", "s", ""), ("other", "s", "")):
        assert at(*wrong) == ("closed", "unknown"), wrong
        with pytest.raises(HTTPException):
            shop.money.start(9, 50_000, "INR", "Mug")


def test_only_sensible_amounts_and_currencies(shop):
    for amount, currency in ((99, "INR"), (0, "INR"), (-500, "INR"), (500.0, "INR"), (True, "INR"), (500, "JPY"), (500, "")):
        with pytest.raises(HTTPException) as problem:
            shop.money.start(1, amount, currency, "Mug")
        assert problem.value.status_code == 400


def test_a_shop_opens_for_everybody_only_with_live_keys(tmp_path):
    site = tmp_path / "site"
    shutil.copytree(Path(__file__).parent / "ready_site", site)
    run.write_project(site, "Notes")
    shutil.copy(ROOT / "site_parts/real_payments.py", site / "app")
    assert guard.payments(site / "app") == "none", "a supplied file that nobody uses is no shop"
    (site / "app/pay.py").write_text("from app.real_payments import add_real_payments\n")
    assert guard.payments(site / "app") == "razorpay"
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("RAZORPAY")}, "PUBLIC_ADDRESS": "https://shop.example"}
    for key in ({}, {"RAZORPAY_KEY_ID": "rzp_test_x", "RAZORPAY_KEY_SECRET": "s"}, {"RAZORPAY_KEY_ID": "rzp_live_x"}):
        done = subprocess.run([sys.executable, "start.py", "8098"], cwd=site, env={**env, **key}, capture_output=True, text=True, timeout=30)
        assert done.returncode == 1 and "live keys" in done.stderr, done.stderr
    assert ready.payments_of(site)[0] is None, "never tried with Razorpay itself"
    (site / "app/pay.py").write_text('CARD = "4242-4242-4242-4242"')
    assert guard.payments(site / "app") == "practice" and ready.payments_of(site)[0] is False


def test_the_check_believes_only_a_finished_test_purchase(shop, bank, tmp_path):
    site = tmp_path / "s"
    (site / "app").mkdir(parents=True)
    (site / "data").mkdir()
    (site / "app/pay.py").write_text("from app.real_payments import add_real_payments\n")
    shop.money.start(1, 50_000, "INR", "Mug")
    shutil.copy(shop.path, site / "data/site.db")
    assert ready.payments_of(site)[0] is None
    bank.pay("order_0")
    shop.money.settle("1")
    shutil.copy(shop.path, site / "data/site.db")
    assert ready.payments_of(site)[0] is True
