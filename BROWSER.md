# Browser tests

A browser test opens the site in a real browser (Chromium, through Playwright for Python) and uses it like a customer. The referee runs it in Docker, with no internet, on a new site with an empty database.

## Fixtures

Browser tests are pytest files with exactly one test function. The referee supplies:

- `desktop`: a Playwright `Page` of a new visitor, 1280 x 800, with the site open.
- `phone`: the same on a phone with a touch screen, 390 x 844.
- `open_page(size)`: one more visitor, with their own empty browser. `size` is `"desktop"` or `"phone"`.
- `settle(page)`: waits until the page has loaded what it needs and is quiet. Call it after every click or key that starts something, before you read the page.
- `site_url`: the address of the site, for `page.goto(site_url)`.

```python
"""Short sentence that says what is wrong."""


def test_page_has_a_title(desktop, settle):
    desktop.reload()
    settle(desktop)
    assert desktop.title() != ""
```

## Results

- `pass`: the page behaves correctly.
- `fail`: a plain `assert` failed. This proves a bug.
- `invalid`: the test crashed, was skipped, or ran into a time limit. This proves nothing.
- `unreliable`: each test runs 3 times, and the results were not all the same. This proves nothing.

Good to know:

- Every Playwright wait has a limit of 5 seconds, and the whole test has 60. If any limit is reached, a failed `assert` does not count, even when the test catches the error. That includes `expect(...)` from Playwright, so do not use it. Use `settle(page)` and then a plain `assert`.
- So look before you click. If a control may be missing, hidden or covered, `assert` that with `is_visible()`, `is_enabled()`, `count()` or `page.evaluate(...)` first.
- The browser refuses to send a form with invalid fields and shows its own hint. That is not a missing message.
- Dialogs (`confirm`, `alert`) are dismissed unless the test answers them with `page.on("dialog", ...)`.
- On a phone, a page that is too wide has a `document.documentElement.scrollWidth` above its `clientWidth` of 390.
