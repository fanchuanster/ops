import argparse
import logging
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from payslips import NotFetched, latest, pay_date, payslip_name

PORTAL_URL = "https://portal.immedis.com/"
PORTAL_HOSTS = ("portal.immedis.com", "oneview.ukg.com")
AUTOMATED_HOSTS = PORTAL_HOSTS + ("login.microsoftonline.com",)
PROFILE_DIR = Path(__file__).parent / ".profile"
PAYSLIP_DIR = Path(__file__).parent / ".payslips"
SCREENSHOT_DIR = Path(__file__).parents[2] / "tmp"
DIAGNOSTIC_SHOT = SCREENSHOT_DIR / "ot_payslips_page.png"
DIAGNOSTIC_TEXT = SCREENSHOT_DIR / "ot_payslips_page.txt"
PAYSLIPS_LINK = re.compile(r"pay ?slips?", re.IGNORECASE)
DOWNLOAD_CONTROL = re.compile(r"download|pdf", re.IGNORECASE)
NEXT_BUTTON = re.compile(r"^(next|continue|sign in|log ?in)$", re.IGNORECASE)
ROW_TEXT = """control => {
  let node = control;
  for (let depth = 0; node && depth < 8; depth += 1, node = node.parentElement) {
    if (/20\\d\\d/.test(node.innerText || '')) return node.innerText;
  }
  return '';
}"""
STEP_MS = 1500
SIGN_IN_ATTEMPTS = 40
HEADED_SIGN_IN_ATTEMPTS = 200
DEFAULT_COUNT = 2

logger = logging.getLogger("ot.fetch_payslips")


def on_portal(page: Page) -> bool:
    return any(host in page.url for host in PORTAL_HOSTS) and "login" not in page.url.lower() and "account" not in page.url.lower()


def signed_in(page: Page) -> bool:
    return on_portal(page) and page.get_by_role("link", name=PAYSLIPS_LINK).or_(page.get_by_role("button", name=PAYSLIPS_LINK)).count() > 0


def click_if_shown(page: Page, control: Locator) -> bool:
    if not control.count():
        return False
    control.first.click()
    return True


def sign_in(page: Page, user: str, attempts: int) -> None:
    page.goto(PORTAL_URL)
    host_typed = "\0"
    for _ in range(attempts):
        page.wait_for_timeout(STEP_MS)
        if signed_in(page):
            return
        if not any(host in page.url for host in AUTOMATED_HOSTS):
            continue
        if click_if_shown(page, page.get_by_role("button", name="REJECT", exact=True).locator("visible=true")):
            continue
        if page.get_by_text("Stay signed in?").count() and click_if_shown(page, page.get_by_role("button", name="Yes")):
            continue
        account = page.get_by_text(user, exact=True)
        if account.count():
            account.first.click()
            continue
        if host_typed in page.url:
            continue
        email = page.locator("input[type=text]:visible" if any(host in page.url for host in PORTAL_HOSTS) else "input[type=email]:visible")
        if email.count() and not email.first.input_value():
            email.first.fill(user)
            page.get_by_role("button", name=NEXT_BUTTON).or_(page.get_by_text("Next", exact=True)).first.click()
            host_typed = page.url.split("/")[2]
    raise NotFetched(f"sign-in did not reach the payroll portal, stuck at {page.url}; try --headed")


def open_payslips(page: Page) -> None:
    page.get_by_role("link", name=PAYSLIPS_LINK).or_(page.get_by_role("button", name=PAYSLIPS_LINK)).first.click()
    page.wait_for_timeout(STEP_MS * 2)
    try:
        download_controls(page).first.wait_for(timeout=60000)
    except PlaywrightTimeout as error:
        raise NotFetched("the payslips page showed no download control") from error


def download_controls(page: Page) -> Locator:
    return page.get_by_role("button", name=DOWNLOAD_CONTROL).or_(page.get_by_role("link", name=DOWNLOAD_CONTROL)).locator("visible=true")


def save(page: Page, control: Locator, target: Path) -> None:
    try:
        with page.expect_download(timeout=60000) as download:
            control.click()
        download.value.save_as(target)
    except PlaywrightTimeout as error:
        raise NotFetched(f"clicking download did not deliver a file for {target.name}") from error


def fetch(page: Page, user: str, count: int, attempts: int) -> list[Path]:
    sign_in(page, user, attempts)
    open_payslips(page)
    controls = download_controls(page)
    rows = [(pay_date(control.evaluate(ROW_TEXT)), index) for index, control in enumerate(controls.all())]
    chosen = latest(rows, count)
    if not chosen:
        raise NotFetched("no dated payslip found on the payslips page")
    PAYSLIP_DIR.mkdir(exist_ok=True)
    saved = []
    for day, index in chosen:
        target = PAYSLIP_DIR / payslip_name(day)
        if not target.exists():
            save(page, controls.nth(index), target)
        logger.info("Payslip %s: %s", day, target)
        saved.append(target)
    return saved


def diagnose(page: Page) -> None:
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    page.screenshot(path=DIAGNOSTIC_SHOT, full_page=True)
    DIAGNOSTIC_TEXT.write_text(f"{page.url}\n\n{page.locator('body').inner_text()}", encoding="utf-8")
    logger.error("page at failure: %s and %s", DIAGNOSTIC_SHOT, DIAGNOSTIC_TEXT)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download the latest payslips from UKG One View (Immedis)")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT, help=f"how many recent payslips, default {DEFAULT_COUNT}")
    parser.add_argument("--email", help="sign in with this email and its own UKG password instead of OT_USERNAME over single sign-on; needs --headed")
    parser.add_argument("--headed", action="store_true", help="show the browser")
    args = parser.parse_args()
    if args.email and not args.headed:
        parser.error("--email signs in with a password typed by a person; add --headed")
    return args


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args()
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            os.fspath(PROFILE_DIR), channel="chrome", headless=not args.headed, accept_downloads=True, viewport={"width": 1400, "height": 1000}
        )
        page = context.pages[0] if context.pages else context.new_page()
        try:
            fetch(page, args.email or os.environ["OT_USERNAME"], args.count, HEADED_SIGN_IN_ATTEMPTS if args.headed else SIGN_IN_ATTEMPTS)
        except NotFetched as error:
            logger.error("not fetched: %s", error)
            diagnose(page)
            sys.exit(1)
        finally:
            context.close()


if __name__ == "__main__":
    main()
