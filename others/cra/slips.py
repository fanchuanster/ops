import json
import logging
import re
from pathlib import Path

from playwright.sync_api import Page

from browser import OVERVIEW_ROUTE, pace, route
from ledger import SIN_PATTERN

SLIPS_DIR = Path(__file__).parent / "slips"
SLIP_LINK = re.compile(r"slip", re.I)
MASKED = "XXX XXX XXX"
LINKS_JS = """() => [...document.querySelectorAll("a[href^='#/ind/']")]
  .map(a => [a.getAttribute('href'), a.innerText.trim().replace(/\\s+/g, ' ')])
  .filter(([, text]) => text)"""

logger = logging.getLogger("cra.slips")


def mask_sin(text: str) -> str:
    return SIN_PATTERN.sub(MASKED, text)


def slip_link(links: list[tuple[str, str]]) -> str | None:
    return next((href for href, text in links if SLIP_LINK.search(text)), None)


def account_links(page: Page) -> list[tuple[str, str]]:
    route(page, OVERVIEW_ROUTE)
    page.wait_for_load_state()
    pace(page)
    return [tuple(link) for link in page.evaluate(LINKS_JS)]


def choose_year(page: Page, year: int) -> bool:
    for select in page.locator("select:visible").all():
        labels = [option.strip() for option in select.locator("option").all_inner_texts()]
        if str(year) in labels:
            select.select_option(label=str(year))
            return True
    control = page.get_by_role("link", name=str(year), exact=True).or_(page.get_by_role("button", name=str(year), exact=True)).or_(page.get_by_role("tab", name=str(year), exact=True))
    if control.count() and control.first.is_visible():
        control.first.click()
        return True
    return False


def read_slips(page: Page, year: int, directory: Path = SLIPS_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    links = account_links(page)
    (directory / "links.json").write_text(json.dumps(links, indent=2), encoding="utf-8")
    href = slip_link(links)
    if href is None:
        raise LookupError(f"no tax slips link among {len(links)} account links; see {directory / 'links.json'}")
    route(page, href)
    page.wait_for_load_state()
    pace(page)
    chosen = choose_year(page, year)
    logger.info("slips page %s; year %s %s", href, year, "selected" if chosen else "not offered as a control, page read as shown")
    if chosen:
        page.wait_for_load_state()
        pace(page)
    target = directory / f"{year}.txt"
    target.write_text(mask_sin(page.locator("body").inner_text()), encoding="utf-8")
    return target
