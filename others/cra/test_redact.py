import pytest
from playwright.sync_api import sync_playwright

from redact import diagnose, redact_text

PASSWORD = "Hunter2!secret"
GRID_VALUE = "Q7Z"
PAGE = f"""<html><body>
<p>CRA Sign-in</p>
<input id="password" type="password" value="{PASSWORD}">
<input id="otp" type="text" value="123456">
<table><tr><th></th><th>A</th></tr><tr><td>1</td><td>{GRID_VALUE}</td></tr></table>
<p>Error: {PASSWORD} rejected</p>
</body></html>"""


def test_every_secret_is_replaced_in_text():
    assert redact_text(f"user u1 pass {PASSWORD} cell {GRID_VALUE}", ["u1", PASSWORD, GRID_VALUE]) == "user [redacted] pass [redacted] cell [redacted]"


def test_empty_secrets_are_ignored():
    assert redact_text("nothing here", ["", None]) == "nothing here"


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        yield browser.new_page()
        browser.close()


def test_diagnostics_on_failure_hold_no_password_or_grid_value(page, tmp_path):
    page.set_content(PAGE)
    shot, text_file = diagnose(page, [PASSWORD, GRID_VALUE], "test", tmp_path)
    text = text_file.read_text(encoding="utf-8")
    assert PASSWORD not in text and GRID_VALUE not in text
    assert page.input_value("#password") == "" and page.locator("table").count() == 0
    assert shot.stat().st_size > 0
