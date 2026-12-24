"""Runs the site as a real server and opens it in a real browser. The referee's own file."""
import socket
import subprocess
import sys
import time
from contextlib import contextmanager

import pytest
from playwright.sync_api import Error, sync_playwright
from playwright.sync_api import TimeoutError as BrowserTimeout

PORT = 8000
SITE_URL = f"http://127.0.0.1:{PORT}"
SERVER = (
    "import sys, uvicorn; from app.main import create_app; "
    f"uvicorn.run(create_app(sys.argv[1]), host='127.0.0.1', port={PORT}, log_level='warning')"
)
SIZES = {
    "desktop": {"viewport": {"width": 1280, "height": 800}},
    "phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True, "device_scale_factor": 2},
}
timeouts = []  # every Playwright time limit that was reached in this process


def _count_timeouts():
    original = BrowserTimeout.__init__

    def counting(self, *args, **kwargs):
        timeouts.append(str(args[0]) if args else "timeout")
        original(self, *args, **kwargs)

    BrowserTimeout.__init__ = counting


_count_timeouts()


@contextmanager
def running_site(db_path):
    server = subprocess.Popen([sys.executable, "-c", SERVER, str(db_path)], cwd="/work")
    try:
        for _ in range(150):
            if server.poll() is not None:
                raise RuntimeError("the site did not start")
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", PORT)) == 0:
                    break
            time.sleep(0.1)
        else:
            raise RuntimeError("the site did not start in 15 seconds")
        yield SITE_URL
    finally:
        server.kill()
        server.wait()


@contextmanager
def running_browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--disable-dev-shm-usage"])
        try:
            yield browser
        finally:
            browser.close()


def new_page(browser, size):
    """A new visitor with an empty browser, who has just opened the site."""
    page = browser.new_context(**SIZES[size]).new_page()
    page.set_default_timeout(5000)
    page.open_requests = set()
    page.script_errors = []
    page.on("request", lambda request: page.open_requests.add(request))
    page.on("requestfinished", lambda request: page.open_requests.discard(request))
    page.on("requestfailed", lambda request: page.open_requests.discard(request))
    page.on("pageerror", lambda error: page.script_errors.append(str(error)))
    page.goto(SITE_URL)
    settled(page)
    return page


def settled(page):
    """Wait until the page has been quiet for 0.4 seconds: no request is open and none was started."""
    quiet = 0
    for _ in range(100):
        page.wait_for_timeout(100)
        quiet = 0 if page.open_requests else quiet + 1
        if quiet == 4:
            return
    raise RuntimeError("the page did not become quiet in 10 seconds")


@pytest.fixture
def site_url(db_path):
    with running_site(db_path) as url:
        yield url


@pytest.fixture
def browser(site_url):
    with running_browser() as running:
        yield running


@pytest.fixture
def open_page(browser):
    return lambda size="desktop": new_page(browser, size)


@pytest.fixture
def desktop(open_page):
    return open_page("desktop")


@pytest.fixture
def phone(open_page):
    return open_page("phone")


@pytest.fixture
def settle():
    return settled


def _causes(error):
    seen = []
    while error is not None and error not in seen:
        seen.append(error)
        error = error.__cause__ or error.__context__
    return seen


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    """A failed assert counts as proof only if no time limit had a part in it."""
    timeouts.clear()
    try:
        return (yield)
    except AssertionError as error:
        trace = error.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        if "playwright" in trace.tb_frame.f_code.co_filename:
            raise RuntimeError("expect() ran into its time limit, and that proves nothing. Use settle() and assert.") from error
        if timeouts or any(isinstance(cause, Error) for cause in _causes(error)):
            raise RuntimeError("The browser ran into a time limit or an error before the assert, so it proves nothing.") from error
        raise
