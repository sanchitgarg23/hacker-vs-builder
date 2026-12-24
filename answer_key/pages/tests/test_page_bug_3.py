"""On a phone, a placed order runs off the screen."""


def test_placed_order_fits_the_phone(phone, settle):
    phone.get_by_label("Email").fill("ana@example.com")
    phone.get_by_label("Password").fill("correct horse")
    phone.get_by_role("button", name="Sign up").click()
    settle(phone)
    phone.get_by_label("Quantity of Enamel mug").fill("1")
    phone.get_by_label("Address").fill("1 Main Street")
    phone.get_by_role("button", name="Place order").click()
    settle(phone)
    if "Enamel mug" not in phone.locator("#orders").inner_text():
        raise RuntimeError("the order was not placed")
    assert phone.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
