import logging
from pathlib import Path

from playwright.sync_api import Page

REDACTED = "[redacted]"
DIAGNOSTIC_DIR = Path(__file__).parents[2] / "tmp"
HIDE_SECRETS_JS = """() => {
  document.querySelectorAll('input').forEach(input => { if (input.type !== 'hidden') input.value = ''; });
  document.querySelectorAll('table').forEach(table => table.replaceWith('[table removed]'));
}"""

logger = logging.getLogger("cra.redact")


def redact_text(text: str, secrets: list[str]) -> str:
    for secret in sorted(filter(None, secrets), key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    return text


def diagnose(page: Page, secrets: list[str], name: str = "failure", directory: Path = DIAGNOSTIC_DIR) -> tuple[Path, Path]:
    directory.mkdir(exist_ok=True)
    shot = directory / f"claude_cra_{name}.png"
    text_file = directory / f"claude_cra_{name}.txt"
    page.evaluate(HIDE_SECRETS_JS)
    page.screenshot(path=shot, full_page=True)
    text_file.write_text(redact_text(f"{page.url}\n\n{page.locator('body').inner_text()}", secrets), encoding="utf-8")
    logger.error("page at failure: %s and %s", shot, text_file)
    return shot, text_file
