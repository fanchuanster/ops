import logging
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

from playwright.sync_api import Page

from browser import pace, route
from ledger import Ledger
from rules import eligible

MAIL_ROUTE = "#/ind/communications/home"
LETTERS_DIR = Path(__file__).parent / "letters"
HTML_DUPLICATE = "(HTML version)"
ROWS_JS = """() => [...document.querySelectorAll('app-com-list-item')].map(item => ({
  title: (item.querySelector('.com-item-title') || {}).innerText?.trim() || '',
  date: (item.querySelector('.com-item-date') || {}).innerText?.trim() || '',
  reference: ((item.querySelector('.com-item-reference-left') || {}).innerText || '').replace('Reference number:', '').trim(),
  unread: !!item.querySelector('.com-item.unread'),
}))"""
SCROLL_JS = """() => {
  const viewport = document.querySelector('cdk-virtual-scroll-viewport') || document.querySelector('.cdk-virtual-scrollable');
  if (!viewport) return false;
  const before = viewport.scrollTop;
  viewport.scrollTop = before + viewport.clientHeight * 0.8;
  return viewport.scrollTop !== before;
}"""
TOP_JS = """() => { const viewport = document.querySelector('cdk-virtual-scroll-viewport'); if (viewport) viewport.scrollTop = 0; }"""
MAX_SCROLLS = 40

logger = logging.getLogger("cra.mail")


@dataclass(frozen=True)
class Row:
    title: str
    day: date
    reference: str
    unread: bool

    @property
    def key(self) -> str:
        return f"{self.day.isoformat()}|{self.title}|{self.reference}"


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def pdf_name(row: Row) -> str:
    return f"{row.day.isoformat()}_{slug(row.title)}.pdf"


def to_rows(raw: list[dict]) -> list[Row]:
    rows = []
    for item in raw:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["date"]):
            rows.append(Row(item["title"], date.fromisoformat(item["date"]), item["reference"], item["unread"]))
    return rows


def wanted(rows: list[Row], limit: date, known: Callable[[str], bool], most: int | None = None) -> list[Row]:
    fresh = [row for row in rows if eligible(row.day, limit) and not row.title.endswith(HTML_DUPLICATE) and not known(row.key)]
    newest_first = sorted(fresh, key=lambda row: row.day, reverse=True)
    return newest_first if most is None else newest_first[:most]


def open_mail(page: Page, base: str) -> None:
    route(page, MAIL_ROUTE)
    page.wait_for_selector("app-com-list-item", timeout=30000)
    pace(page)


def list_rows(page: Page, limit: date) -> list[Row]:
    seen: dict[str, Row] = {}
    for _ in range(MAX_SCROLLS):
        for row in to_rows(page.evaluate(ROWS_JS)):
            seen.setdefault(row.key, row)
        if seen and min(row.day for row in seen.values()) < limit:
            break
        if not page.evaluate(SCROLL_JS):
            break
        page.wait_for_timeout(800)
    page.evaluate(TOP_JS)
    return sorted(seen.values(), key=lambda row: row.day, reverse=True)


def find_row(page: Page, row: Row):
    for _ in range(MAX_SCROLLS):
        item = page.locator("app-com-list-item").filter(has_text=row.title).filter(has_text=row.day.isoformat())
        if row.reference:
            item = item.filter(has_text=row.reference)
        if item.count():
            return item.first
        if not page.evaluate(SCROLL_JS):
            break
        page.wait_for_timeout(800)
    raise LookupError(f"letter {row.title} of {row.day} is no longer in the mail list")


def download(page: Page, base: str, row: Row, directory: Path) -> Path:
    find_row(page, row).locator(".com-item-title").click()
    pace(page)
    page.locator("button", has_text="Open").first.click()
    page.wait_for_url(re.compile("openLetter"), timeout=20000)
    pace(page)
    with page.expect_download(timeout=30000) as info:
        page.locator("button", has_text="PDF").first.click()
    target = directory / pdf_name(row)
    if target.exists():
        target = directory / f"{target.stem}_{row.reference or 'b'}.pdf"
    info.value.save_as(target)
    page.go_back()
    page.wait_for_selector("app-com-list-item", timeout=30000)
    pace(page)
    return target


def fetch_new(page: Page, base: str, ledger: Ledger, limit: date, directory: Path = LETTERS_DIR, most: int | None = None) -> list[str]:
    directory.mkdir(parents=True, exist_ok=True)
    open_mail(page, base)
    rows = wanted(list_rows(page, limit), limit, ledger.knows, most)
    logger.info("%d new letter(s) since %s", len(rows), limit)
    added = []
    for row in rows:
        pdf = download(page, base, row, directory)
        digest, new = ledger.add_pdf(pdf, row.key, row.day, row.title)
        ledger.save()
        if new:
            added.append(digest)
            logger.info("saved %s", pdf.name)
    return added
