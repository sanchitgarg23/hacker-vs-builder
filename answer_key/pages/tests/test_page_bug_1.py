"""My orders shows a total that ignores the quantities."""


def test_order_total_counts_the_quantity(desktop, settle):
    desktop.get_by_label("Email").fill("ana@example.com")
    desktop.get_by_label("Password").fill("correct horse")
    desktop.get_by_role("button", name="Sign up").click()
    settle(desktop)
    desktop.get_by_label("Quantity of Enamel mug").fill("3")
    desktop.get_by_label("Quantity of Pocket notebook").fill("2")
    desktop.get_by_label("Address").fill("1 Main Street")
    desktop.get_by_role("button", name="Place order").click()
    settle(desktop)
    orders = desktop.locator("#orders").inner_text()
    if "Enamel mug" not in orders:
        raise RuntimeError("the order was not placed")
    assert "49.00" in orders
