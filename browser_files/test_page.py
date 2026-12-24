"""The page opens on a desktop and on a phone, and its script runs without errors."""


def test_page_opens(desktop, phone):
    for page in (desktop, phone):
        assert page.script_errors == []
        assert page.locator("body").inner_text().strip() != ""
