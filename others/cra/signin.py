import logging
import re
from dataclasses import dataclass

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from browser import pace
from keychain import Grid

SIGN_IN_URL = "https://ams-sga.cra-arc.gc.ca/gol-ged/awsc/amss/entry?target=login&lang=en&program=spoe&idp=cms"
WELCOME_URL_PART = "/gol-ged/mima/ngbeta/"
CELL_REF = re.compile(r"\b([A-E])\s*-?\s*([1-5])\b")
POLL_MS = 1500
UNATTENDED_POLLS = 60
OWNER_POLLS = 600
SUBMIT_WAIT_MS = 20000

logger = logging.getLogger("cra.signin")


class SignInError(Exception):
    pass


class SignInRejected(SignInError):
    pass


class CaptchaShown(SignInError):
    pass


class GridNotOffered(SignInError):
    pass


class UnknownChallenge(SignInError):
    pass


class SignInTimeout(SignInError):
    pass


@dataclass(frozen=True)
class Credentials:
    user_id: str
    password: str


def visible(locator: Locator) -> bool:
    return locator.count() > 0 and locator.first.is_visible()


def captcha_visible(page: Page) -> bool:
    for frame in page.locator("iframe[src*='hcaptcha']").all():
        box = frame.bounding_box() if frame.is_visible() else None
        if box and box["width"] > 100 and box["height"] > 100:
            return True
    return False


def signed_in(page: Page) -> bool:
    return WELCOME_URL_PART in page.url and visible(page.get_by_role("button", name=re.compile("sign out", re.I)).or_(page.get_by_role("link", name=re.compile("sign out", re.I))))


def session_alive(page: Page) -> bool:
    if WELCOME_URL_PART not in page.url:
        return False
    page.goto(page.url.split("#")[0] + "#/spoe")
    page.wait_for_timeout(POLL_MS * 2)
    return signed_in(page)


def grid_inputs(page: Page) -> list[tuple[str, Locator]]:
    fields = []
    for field in page.locator("input[type=text], input[type=password], input:not([type])").all():
        if not field.is_visible():
            continue
        label = field.evaluate(
            """e => {
              const byFor = e.id && document.querySelector(`label[for="${e.id}"]`);
              return [byFor && byFor.innerText, e.getAttribute('aria-label'), e.closest('label') && e.closest('label').innerText,
                      e.parentElement && e.parentElement.innerText].filter(Boolean).join(' ');
            }"""
        )
        match = CELL_REF.search(label or "")
        if match:
            fields.append((f"{match.group(1)}{match.group(2)}", field))
    return fields


def submit(page: Page, control: Locator) -> None:
    before = page.url
    control.click()
    try:
        page.wait_for_url(lambda url: url != before, timeout=SUBMIT_WAIT_MS)
    except PlaywrightTimeout:
        logger.info("page address unchanged after submit")
    page.wait_for_load_state()


def answer_grid(page: Page, grid: Grid) -> None:
    fields = grid_inputs(page)
    heading = page.locator("h1, h2").first.inner_text() if page.locator("h1, h2").count() else ""
    logger.info("grid challenge %r asks for cells %s", heading.strip(), ", ".join(cell for cell, _ in fields))
    if not fields:
        raise UnknownChallenge("the passcode grid challenge names no cell this script can read")
    for cell, field in fields:
        field.fill(grid.cells[cell])
        pace(page)
    submit(page, page.locator("#submitButton, button[type=submit], input[type=submit]").first)


def sign_in(page: Page, credentials: Credentials, grid: Grid | None) -> None:
    owner_mfa = grid is None
    page.goto(SIGN_IN_URL)
    password_sent = grid_sent = False
    for _ in range(OWNER_POLLS if owner_mfa else UNATTENDED_POLLS):
        page.wait_for_timeout(POLL_MS)
        if signed_in(page):
            logger.info("signed in")
            return
        if captcha_visible(page):
            raise CaptchaShown("CRA is showing a captcha puzzle")
        if visible(page.locator("#userid")):
            if password_sent:
                raise SignInRejected("CRA rejected the user ID or password")
            logger.info("CMS.30: sending user ID and password")
            page.fill("#userid", credentials.user_id)
            pace(page)
            page.fill("#password", credentials.password)
            pace(page)
            submit(page, page.locator("#submitButton"))
            password_sent = True
            continue
        if visible(page.locator("#submitBtn")) and "sign-in information" in page.title().lower():
            logger.info("CMS.31: last sign-in notice")
            pace(page)
            submit(page, page.locator("#submitBtn"))
            continue
        if visible(page.locator("input[name=selectedTarget]")):
            if owner_mfa:
                if not visible(page.locator("#totp")):
                    raise SignInError("CRA did not offer the authenticator app")
                logger.info("AMS.tfa0b: choosing the authenticator app for the owner")
                page.check("#totp")
                pace(page)
                submit(page, page.locator("#submitButton"))
                continue
            if not visible(page.locator("#gridID")):
                raise GridNotOffered("CRA did not offer the passcode grid")
            logger.info("AMS.tfa0b: choosing the passcode grid")
            page.check("#gridID")
            pace(page)
            submit(page, page.locator("#submitButton"))
            continue
        if not owner_mfa and "/2fa/" in page.url and "selectmethod" not in page.url:
            if grid_sent:
                raise SignInRejected("CRA rejected the passcode grid answer")
            logger.info("grid challenge at %s", page.url.split("?")[0])
            answer_grid(page, grid)
            grid_sent = True
    raise SignInTimeout(f"sign-in did not reach the Welcome page; last page {page.url.split('?')[0]}")


def enter_individual_account(page: Page) -> None:
    if "#/ind/" in page.url:
        return
    page.get_by_text("Individual", exact=False).first.click()
    page.wait_for_url(re.compile("#/ind/"), timeout=30000)
    page.wait_for_selector("a[href='#/ind/communications/home']", timeout=30000)
    pace(page)
    logger.info("entered the Individual account")


def sign_out_control(page: Page) -> Locator:
    name = re.compile("sign out", re.I)
    return page.get_by_role("button", name=name).or_(page.get_by_role("link", name=name))


def sign_out(page: Page) -> None:
    if WELCOME_URL_PART in page.url and not visible(sign_out_control(page)):
        page.goto(page.url.split("#")[0] + "#/spoe")
        page.wait_for_timeout(POLL_MS * 2)
    if not visible(sign_out_control(page)):
        menu = page.get_by_role("button", name=re.compile("expand_more"))
        if visible(menu):
            menu.first.click()
            pace(page)
    control = sign_out_control(page)
    if not visible(control):
        logger.warning("no Sign out control on %s", page.url.split("?")[0])
        return
    control.first.click()
    page.wait_for_timeout(POLL_MS * 3)
    logger.info("signed out; now on %s", page.url.split("?")[0])
