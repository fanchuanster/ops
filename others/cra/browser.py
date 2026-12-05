import os
import random
import re
import socket
import subprocess
import time
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

PROFILE_DIR = Path(__file__).parent / ".profile"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
DEFAULT_PORT = 9334
OFF_SCREEN = "--window-position=-3000,-3000"
HEADLESS = ("--headless=new", "--screen-info={1440x900}", "--window-size=1440,820")
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
PACE_SECONDS = (1.0, 3.0)
START_TIMEOUT_SECONDS = 30

logger = logging.getLogger("cra.browser")


def port_open(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


def user_agent(version_text: str) -> str:
    major = re.search(r"(\d+)\.\d+\.\d+", version_text)
    if not major:
        raise RuntimeError(f"cannot read Chrome's version from {version_text!r}")
    return USER_AGENT.format(major=major.group(1))


def window_args(visible: bool, headless: bool) -> list[str]:
    if headless:
        version = subprocess.run([CHROME, "--version"], capture_output=True, text=True, timeout=30).stdout
        return [*HEADLESS, f"--user-agent={user_agent(version)}"]
    return [] if visible else [OFF_SCREEN]


def start_chrome(visible: bool, port: int, headless: bool = False) -> subprocess.Popen:
    args = [CHROME, f"--user-data-dir={os.fspath(PROFILE_DIR)}", f"--remote-debugging-port={port}", "--no-first-run", "--no-default-browser-check", *window_args(visible, headless)]
    process = subprocess.Popen([*args, "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while not port_open(port):
        if time.monotonic() > deadline or process.poll() is not None:
            process.kill()
            raise RuntimeError("Chrome did not open its debug port")
        time.sleep(0.25)
    return process


@dataclass
class Session:
    browser: Browser
    context: BrowserContext
    page: Page
    reused: bool
    keep: bool = False


def quit_chrome(browser: Browser) -> None:
    try:
        browser.new_browser_cdp_session().send("Browser.close")
    except Exception:
        logger.warning("Chrome did not acknowledge the close request")


@contextmanager
def chrome(visible: bool, debug_port: int = DEFAULT_PORT, headless: bool = False) -> Iterator[Session]:
    reused = port_open(debug_port)
    process = None if reused else start_chrome(visible, debug_port, headless)
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{debug_port}")
        context = browser.contexts[0]
        page = context.pages[0] if context.pages else context.new_page()
        session = Session(browser, context, page, reused)
        try:
            yield session
        finally:
            if not session.keep:
                quit_chrome(browser)
    if process is not None and not session.keep:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def pace(page: Page) -> None:
    page.wait_for_timeout(random.uniform(*PACE_SECONDS) * 1000)


OVERVIEW_ROUTE = "#/ind/overview"


def click_route(page: Page, hash_route: str) -> bool:
    link = page.locator(f"a[href='{hash_route}']:visible")
    if not link.count():
        return False
    link.first.click()
    page.wait_for_url(lambda url: hash_route.lstrip("#") in url, timeout=30000)
    page.wait_for_load_state()
    return True


def route(page: Page, hash_route: str) -> None:
    if click_route(page, hash_route):
        return
    if hash_route != OVERVIEW_ROUTE and click_route(page, OVERVIEW_ROUTE):
        page.wait_for_selector(f"a[href='{hash_route}']:visible", timeout=30000)
        if click_route(page, hash_route):
            return
    raise LookupError(f"no link to {hash_route} on {page.url.split('#')[-1]}")
