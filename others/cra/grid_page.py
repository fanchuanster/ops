import logging
import re
from datetime import date, datetime

from playwright.sync_api import Page

from browser import pace
from keychain import GRID_CELLS, Grid

EXPIRY = re.compile(r"expire on\s+([A-Z][a-z]+ \d{1,2}, \d{4})")
READ_TABLE_JS = """() => {
  const table = document.querySelector('table');
  if (!table) return null;
  const rows = [...table.rows];
  const columns = [...rows[0].cells].map(cell => cell.innerText.trim());
  const cells = {};
  rows.slice(1).forEach(row => {
    const label = row.cells[0].innerText.trim();
    [...row.cells].slice(1).forEach((cell, index) => { cells[columns[index + 1] + label] = cell.innerText.trim(); });
  });
  return cells;
}"""
CONFIRM = re.compile(r"^(yes|confirm|continue|generate|ok)\b", re.I)

logger = logging.getLogger("cra.grid")


class GridPageError(Exception):
    pass


def open_grid_page(page: Page) -> None:
    page.get_by_text("Security settings", exact=True).first.click()
    pace(page)
    page.get_by_role("link", name="Continue to Multi-factor authentication").or_(page.get_by_role("button", name="Continue to Multi-factor authentication")).first.click()
    pace(page)
    page.get_by_role("link", name="Passcode grid", exact=True).click()
    page.wait_for_selector("table", timeout=20000)
    pace(page)


def read_grid(page: Page) -> Grid:
    cells = page.evaluate(READ_TABLE_JS)
    if not cells or set(cells) != set(GRID_CELLS):
        raise GridPageError("the passcode grid page does not show a 5 by 5 grid")
    match = EXPIRY.search(page.locator("body").inner_text())
    if not match:
        raise GridPageError("the passcode grid page shows no expiry date")
    return Grid(cells, datetime.strptime(match.group(1), "%B %d, %Y").date())


def generate_new_grid(page: Page, old: Grid) -> Grid:
    page.get_by_role("button", name="Delete and generate new grid").click()
    pace(page)
    for _ in range(3):
        confirm = page.get_by_role("button", name=CONFIRM)
        if confirm.count() and confirm.first.is_visible():
            confirm.first.click()
            pace(page)
    for _ in range(20):
        page.wait_for_timeout(1500)
        try:
            fresh = read_grid(page)
        except GridPageError:
            continue
        if fresh.cells != old.cells:
            logger.info("new passcode grid expires %s", fresh.expires)
            return fresh
    raise GridPageError("no new passcode grid appeared after asking for one")


def expires_in_days(grid: Grid, today: date) -> int:
    return (grid.expires - today).days
