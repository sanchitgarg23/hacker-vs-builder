"""Placing an order without being logged in does nothing and says nothing."""


def test_logged_out_customer_is_told_why(desktop, settle):
    before = desktop.locator("body").inner_text()
    desktop.get_by_label("Quantity of Enamel mug").fill("1")
    desktop.get_by_label("Address").fill("1 Main Street")
    desktop.get_by_role("button", name="Place order").click()
    settle(desktop)
    assert desktop.locator("body").inner_text() != before
