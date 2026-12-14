import argparse
import logging
import os
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

WELCOME_URL = "https://rdapps.otxlab.net/quixy/#/welcome"
SUBMIT_URL = "https://rdapps.otxlab.net/quixy/#/submit/type/CPE%20Incident"
PROFILE_DIR = Path(__file__).parent / ".profile"
SCREENSHOT_DIR = Path(__file__).parents[2] / "tmp"
PREVIEW = SCREENSHOT_DIR / "ot_quixy_preview.png"
SUBMITTED = SCREENSHOT_DIR / "ot_quixy_submitted.png"
PRODUCT_PRESETS = {
    "lre": ("Application Delivery Management", "Performance Engineering", "Enterprise Performance Engineering"),
}
STEP_MS = 1500
SIGN_IN_ATTEMPTS = 30

logger = logging.getLogger("ot.quixy_ticket")


class TicketFailed(Exception):
    pass


def signed_in(page: Page) -> bool:
    return page.url.startswith("https://rdapps.otxlab.net/quixy/")


def sign_in(page: Page, user: str) -> None:
    page.goto(WELCOME_URL)
    for _ in range(SIGN_IN_ATTEMPTS):
        page.wait_for_timeout(STEP_MS)
        if signed_in(page) and page.get_by_text("My Work", exact=True).count():
            return
        account = page.get_by_text(user, exact=True)
        if account.count():
            account.first.click()
            continue
        email = page.locator("input[type=email]:visible")
        if email.count():
            email.fill(user)
            page.get_by_role("button", name="Next").click()
    raise TicketFailed(f"sign-in did not reach Quixy, stuck at {page.url}; try --headed")


def choose_product(page: Page, level: int, name: str) -> None:
    page.locator("button.swf-select:visible").nth(level + 1).click()
    option = page.get_by_text(name, exact=True).locator("visible=true")
    option.first.wait_for(timeout=15000)
    option.first.click()
    page.wait_for_timeout(STEP_MS)


def open_manual_form(page: Page, products: tuple[str, ...], show_all: bool) -> None:
    page.goto(SUBMIT_URL)
    page.get_by_text("Manual submit").first.wait_for(timeout=30000)
    if show_all:
        page.get_by_text("Show all products").click()
    for level, name in enumerate(products):
        choose_product(page, level, name)
    page.get_by_role("button", name="Submit", exact=True).first.click()
    page.locator("text=/^Loading /").first.wait_for(state="attached", timeout=30000)
    page.locator("text=/^Loading /").first.wait_for(state="detached", timeout=180000)
    denied = page.get_by_text("Access is denied")
    if denied.count():
        raise TicketFailed(denied.first.inner_text())
    page.wait_for_timeout(STEP_MS)


def fill_field(page: Page, label: str, value: str) -> None:
    field = page.get_by_label(label, exact=False).locator("visible=true")
    if not field.count():
        raise TicketFailed(f"no form field labelled '{label}'")
    field.first.fill(value)


def parse_field(text: str) -> tuple[str, str]:
    label, separator, value = text.partition("=")
    if not separator or not label.strip():
        raise argparse.ArgumentTypeError(f"expected 'Label=value', got: {text}")
    return label.strip(), value


def attach(page: Page, files: list[Path]) -> None:
    if not files:
        return
    page.locator("input[type=file]").first.set_input_files([os.fspath(file) for file in files])
    for file in files:
        page.get_by_text(file.name).first.wait_for(timeout=60000)


def preview(page: Page) -> None:
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    page.screenshot(path=PREVIEW, full_page=True)
    logger.info("Preview: %s", PREVIEW)


def submit(page: Page) -> None:
    page.get_by_role("button", name="Submit", exact=True).locator("visible=true").last.click()
    page.wait_for_timeout(STEP_MS * 4)
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    page.screenshot(path=SUBMITTED, full_page=True)
    logger.info("Submitted: %s", page.url)
    logger.info("Screenshot: %s", SUBMITTED)


def raise_ticket(page: Page, args: argparse.Namespace) -> None:
    sign_in(page, os.environ["OT_USERNAME"])
    open_manual_form(page, tuple(args.product), args.show_all)
    for label, value in args.field:
        fill_field(page, label, value)
    attach(page, args.attach)
    preview(page)
    if not args.submit:
        logger.info("not submitted; re-run with --submit to raise the ticket")
        return
    submit(page)


def existing_file(text: str) -> Path:
    path = Path(text)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"no such file: {text}")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Raise a CPE Incident to R&D through Quixy")
    parser.add_argument("--team", choices=sorted(PRODUCT_PRESETS), help="preset product path, e.g. lre")
    parser.add_argument("--product", action="append", default=[], help="product dropdown value, repeat for each level")
    parser.add_argument("--show-all", action="store_true", help="tick 'Show all products'")
    parser.add_argument("--field", type=parse_field, action="append", default=[], help="form field as 'Label=value'; repeat")
    parser.add_argument("--attach", type=existing_file, action="append", default=[], help="file to attach; repeat")
    parser.add_argument("--submit", action="store_true", help="submit the ticket; without it the form is only filled and previewed")
    parser.add_argument("--headed", action="store_true", help="show the browser")
    args = parser.parse_args()
    if args.team and not args.product:
        args.product = list(PRODUCT_PRESETS[args.team])
    if not args.product:
        parser.error("give --team or at least one --product")
    return args


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args()
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            os.fspath(PROFILE_DIR), channel="chrome", headless=not args.headed, viewport={"width": 1400, "height": 1000}
        )
        try:
            raise_ticket(context.pages[0] if context.pages else context.new_page(), args)
        except TicketFailed as error:
            logger.error("ticket failed: %s", error)
            sys.exit(1)
        finally:
            context.close()


if __name__ == "__main__":
    main()
