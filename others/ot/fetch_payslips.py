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

PORTAL_URL = "https://portal.people.adp.com/oneux/ui/#/pay"
PORTAL_HOST = "portal.people.adp.com"
SIGN_IN_HOST = "login.microsoftonline.com"
PROFILE_DIR = Path(__file__).parent / ".profile"
PAYSLIP_DIR = Path(__file__).parent / ".payslips"
SCREENSHOT_DIR = Path(__file__).parents[2] / "tmp"
DIAGNOSTIC_SHOT = SCREENSHOT_DIR / "ot_payslips_page.png"
DIAGNOSTIC_TEXT = SCREENSHOT_DIR / "ot_payslips_page.txt"
PAY_DATE_TEXT = re.compile(r"[A-Z][a-z]{2} \d{1,2}, \d{4}")
NEXT_BUTTON = re.compile(r"^(next|continue|sign in|log ?in)$", re.IGNORECASE)
STEP_MS = 1500
SIGN_IN_ATTEMPTS = 40
HEADED_SIGN_IN_ATTEMPTS = 200
DEFAULT_COUNT = 2

logger = logging.getLogger("ot.fetch_payslips")


def pay_rows(page: Page) -> Locator:
    return page.locator("li").filter(has_text=PAY_DATE_TEXT).locator("visible=true")


def signed_in(page: Page) -> bool:
    return PORTAL_HOST in page.url and pay_rows(page).count() > 0


def click_if_shown(page: Page, control: Locator) -> bool:
    if not control.count():
        return False
    control.first.click()
    return True


def sign_in(page: Page, user: str, attempts: int) -> None:
    page.goto(PORTAL_URL)
    for _ in range(attempts):
        page.wait_for_timeout(STEP_MS)
        if signed_in(page):
            return
        if SIGN_IN_HOST not in page.url:
            continue
        if page.get_by_text("Stay signed in?").count() and click_if_shown(page, page.get_by_role("button", name="Yes")):
            continue
        account = page.get_by_text(user, exact=True)
        if account.count():
            account.first.click()
            continue
        email = page.locator("input[type=email]:visible")
        if email.count() and not email.first.input_value():
            email.first.fill(user)
            page.get_by_role("button", name=NEXT_BUTTON).or_(page.get_by_text("Next", exact=True)).first.click()
    raise NotFetched(f"sign-in did not reach the payroll portal, stuck at {page.url}; try --headed")


def save(page: Page, row: Locator, target: Path) -> None:
    try:
        row.click()
        page.get_by_text("View statement").first.click()
        page.get_by_text("View current statement").click()
        with page.expect_download(timeout=60000) as download:
            page.get_by_role("button", name="Download PDF").click(timeout=60000)
        download.value.save_as(target)
    except PlaywrightTimeout as error:
        raise NotFetched(f"no statement was delivered for {target.name}") from error
    page.get_by_role("link", name="Back").or_(page.get_by_role("button", name="Back")).first.click()
    pay_rows(page).first.wait_for(timeout=60000)


def fetch(page: Page, user: str, count: int, attempts: int) -> list[Path]:
    sign_in(page, user, attempts)
    rows = pay_rows(page)
    dated = [(pay_date(row.inner_text()), index) for index, row in enumerate(rows.all())]
    chosen = latest(dated, count)
    if not chosen:
        raise NotFetched("no dated pay statement found on the Pay page")
    PAYSLIP_DIR.mkdir(exist_ok=True)
    saved = []
    for day, index in chosen:
        target = PAYSLIP_DIR / payslip_name(day)
        if not target.exists():
            save(page, pay_rows(page).nth(index), target)
        logger.info("Payslip %s: %s", day, target)
        saved.append(target)
    return saved


def diagnose(page: Page) -> None:
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    page.screenshot(path=DIAGNOSTIC_SHOT, full_page=True)
    DIAGNOSTIC_TEXT.write_text(f"{page.url}\n\n{page.locator('body').inner_text()}", encoding="utf-8")
    logger.error("page at failure: %s and %s", DIAGNOSTIC_SHOT, DIAGNOSTIC_TEXT)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download the latest payslips from ADP Global Payroll")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT, help=f"how many recent payslips, default {DEFAULT_COUNT}")
    parser.add_argument("--headed", action="store_true", help="show the browser")
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args()
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            os.fspath(PROFILE_DIR), channel="chrome", headless=not args.headed, accept_downloads=True, viewport={"width": 1400, "height": 1000}
        )
        page = context.pages[0] if context.pages else context.new_page()
        try:
            fetch(page, os.environ["OT_USERNAME"], args.count, HEADED_SIGN_IN_ATTEMPTS if args.headed else SIGN_IN_ATTEMPTS)
        except NotFetched as error:
            logger.error("not fetched: %s", error)
            diagnose(page)
            sys.exit(1)
        finally:
            context.close()


if __name__ == "__main__":
    main()
