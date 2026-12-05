import re
from datetime import date, datetime

from playwright.sync_api import Page

from browser import pace
from browser import route as route_to

SAVINGS_ROUTE = "#/ind/savings/savings-plan-summary"
ACCOUNTS_ROUTE = "#/ind/accounting/accounting-summary"
BENEFITS_ROUTE = "#/ind/benefits/benefits-summary"
MONEY = r"(\$[\d,]+\.\d{2}|not available)"
SAVINGS_PATTERNS = {
    "rrsp_deduction_limit": re.compile(rf"RRSP deduction limit for \d{{4}}:\s*{MONEY}"),
    "rrsp_contribution_room": re.compile(rf"RRSP contribution room for \d{{4}}:\s*{MONEY}"),
    "tfsa_room": re.compile(rf"TFSA contribution room:\s*{MONEY}"),
    "fhsa_room": re.compile(rf"FHSA participation room:\s*{MONEY}"),
}
TFSA_AS_OF = re.compile(r"TFSA contribution room:.*?As of ([A-Z][a-z]+ \d{1,2}(?:st|nd|rd|th)?,? \d{4})", re.S)
BALANCE = re.compile(r"Income tax balance:\s*(\$[\d,]+\.\d{2})(\s*Credit)?")
AVAILABLE = re.compile(r"Available payment\(s\).*?Balance:\s*(\$[\d,]+\.\d{2})", re.S)
PAYMENT_ROW = re.compile(r"([A-Z][a-z]+ \d{1,2}, \d{4})\s+([\d,]+\.\d{2})\s+(Issued|Expected|Cancelled|Returned)")
PAYMENT_LINK_JS = """() => [...document.querySelectorAll("a[href*='benefits/payments/']")].map(a => {
  let node = a;
  for (let depth = 0; depth < 8 && node.parentElement; depth += 1) {
    node = node.parentElement;
    const heading = node.querySelector('h2, h3, h4');
    if (heading) return [heading.innerText.trim(), a.getAttribute('href')];
  }
  return [a.getAttribute('href'), a.getAttribute('href')];
})"""
PAYMENT_HISTORY_DAYS = 366


def first(pattern: re.Pattern, text: str) -> str | None:
    match = pattern.search(text)
    if not match or match.group(1) == "not available":
        return None
    return match.group(1)


def parse_savings(text: str) -> dict:
    figures = {name: first(pattern, text) for name, pattern in SAVINGS_PATTERNS.items()}
    as_of = TFSA_AS_OF.search(text)
    figures["tfsa_as_of"] = as_of.group(1) if as_of else None
    return figures


def parse_accounts(text: str) -> dict:
    balance = BALANCE.search(text)
    owing = None
    if balance:
        owing = f"{balance.group(1)} credit" if balance.group(2) else balance.group(1)
    return {"balance": owing, "available_credit": first(AVAILABLE, text)}


def parse_payments(text: str, program: str, today: date) -> list[dict]:
    payments = []
    for day, amount, status in PAYMENT_ROW.findall(text):
        paid = datetime.strptime(day, "%B %d, %Y").date()
        if status != "Issued" or paid > today or (today - paid).days > PAYMENT_HISTORY_DAYS:
            continue
        payments.append({"date": paid.isoformat(), "program": program, "amount": f"${amount}"})
    return payments


def page_text(page: Page, base: str, hash_route: str) -> str:
    route_to(page, hash_route)
    page.wait_for_selector("text=As of", timeout=30000)
    pace(page)
    return page.locator("body").inner_text()


def read_summary(page: Page, base: str, today: date) -> dict:
    figures = {**parse_savings(page_text(page, base, SAVINGS_ROUTE)), **parse_accounts(page_text(page, base, ACCOUNTS_ROUTE))}
    page_text(page, base, BENEFITS_ROUTE)
    payments = []
    for program, href in page.evaluate(PAYMENT_LINK_JS):
        payments.extend(parse_payments(page_text(page, base, href), program, today))
        page.go_back()
        page.wait_for_selector("a[href*='benefits/payments/']", timeout=30000)
    return {"read_at": today.isoformat(), "figures": figures, "payments": sorted(payments, key=lambda payment: payment["date"], reverse=True)}
