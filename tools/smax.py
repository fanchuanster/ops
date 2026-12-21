r"""File and review SMAX service requests from the command line.

    python tools/smax.py legacy-email --account jane.doe --email jane.doe@microfocus.com
    python tools/smax.py legacy-email --account a.b --email a.b@microfocus.com --draft
    python tools/smax.py list --state open

Fills the Domain Management offering and submits it; --draft fills the form
and stops for review without filing. SMAX_URL, SMAX_USER and SMAX_PWD come from the process
environment, falling back to the Windows User store for a session started
before they were set. No value is ever printed.
"""

import argparse
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

OFFERING_PATH = "/offeringPage/17746"
RENDER_TIMEOUT_MS = 90_000
LOGIN_ATTEMPT_MS = 45_000
LOGIN_ATTEMPTS = 2
DRAFT_SHOT = Path("tmp") / "smax_draft.png"
LOGIN_SHOT = Path("tmp") / "smax_login_failed.png"
ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
REQUEST_ROW = re.compile(r"^(\d{6,}):\s*\n(.+)\n(.+)$", re.MULTILINE)
PORTAL_READY_JS = "!!document.body && document.body.innerText.includes('Approvals')"

log = logging.getLogger("smax")

REQUESTER_DEFAULTS = {
    "Urgency": "This issue partially blocks my work",
    "Impact": "Multiple users",
    "Requester's Product": "ADM ART Support and SaaS Prod Line",
    "Requester's Product Group": "ADM",
    "Requester's Function": "SaaS",
    "Datacenter Location": "AMS/Canada/Toronto/MCC/TMD01/Trade",
    "Domain Services Options": "Active Directory/Account Services",
    "Domain Name": "Infra.mms",
    "Select Action": "Modify",
    "Request Service On": "Personal Account",
}
REQUIRED_DROPDOWNS = tuple(REQUESTER_DEFAULTS)
FIELD_FLAGS = {
    "Urgency": "--urgency",
    "Impact": "--impact",
    "Requester's Product": "--product",
    "Requester's Product Group": "--product-group",
    "Requester's Function": "--function",
    "Datacenter Location": "--datacenter",
    "Domain Name": "--domain",
}


class SmaxError(Exception):
    pass


def read_env(name):
    value = os.environ.get(name)
    if value:
        return value
    out = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"[Environment]::GetEnvironmentVariable('{name}','User')",
        ],
        capture_output=True,
        text=True,
    ).stdout
    value = ANSI.sub("", out).strip()
    if not value:
        raise SmaxError(f"{name} is not set in the environment or the Windows User store")
    return value


def portal_base(url):
    return url.split("?")[0].rstrip("/"), url.partition("?")[2]


def portal_url(url, path):
    base, query = portal_base(url)
    return f"{base}{path}?{query}" if query else f"{base}{path}"


def wait_for_portal(page, timeout=RENDER_TIMEOUT_MS):
    page.wait_for_function(PORTAL_READY_JS, timeout=timeout)


def sign_in(page, url, user, password):
    page.goto(url, wait_until="load", timeout=RENDER_TIMEOUT_MS)
    page.wait_for_function(f"!!document.querySelector('#username') || {PORTAL_READY_JS}", timeout=RENDER_TIMEOUT_MS)
    if not page.locator("#username").count():
        return True
    page.fill("#username", user)
    page.fill("#password", password)
    page.click("input[type=submit]")
    try:
        wait_for_portal(page, LOGIN_ATTEMPT_MS)
    except PlaywrightTimeout:
        return False
    return True


def login(page, url, user, password):
    for _attempt in range(LOGIN_ATTEMPTS):
        if sign_in(page, url, user, password):
            return
    LOGIN_SHOT.parent.mkdir(exist_ok=True)
    page.screenshot(path=str(LOGIN_SHOT))
    raise SmaxError(f"login failed at {page.url.split('?')[0]} after {LOGIN_ATTEMPTS} attempts; screenshot: {LOGIN_SHOT}")


def dropdown(page, label):
    return page.locator(f'input[aria-label^="{label}"]').first


def pick(page, label, value):
    box = dropdown(page, label)
    box.scroll_into_view_if_needed()
    box.click()
    box.type(value, delay=30)
    option = page.get_by_role("option", name=value, exact=True)
    try:
        option.first.wait_for(timeout=10_000)
    except PlaywrightTimeout:
        offered = [o.strip() for o in page.locator("[role=option]").all_inner_texts()]
        page.keyboard.press("Escape")
        raise SmaxError(f"{label}: '{value}' is not offered; matching options: {offered[:15]}")
    option.first.click()
    page.wait_for_timeout(1500)


def type_justification(page, text):
    editor = page.locator('div[aria-label="Business justification"]').first
    editor.scroll_into_view_if_needed()
    editor.click()
    for index, line in enumerate(text.split("\n")):
        if index:
            page.keyboard.press("Enter")
        page.keyboard.type(line)


def open_offering(page, url):
    page.goto(url, wait_until="load")
    wait_for_portal(page)
    recent = page.get_by_text("Domain Management", exact=True).first
    try:
        recent.wait_for(timeout=30_000)
    except PlaywrightTimeout:
        page.goto(portal_url(url, "/saw/ess" + OFFERING_PATH), wait_until="load")
    else:
        recent.click()
    page.wait_for_selector("#smax-basic-form-0-DisplayLabel", timeout=RENDER_TIMEOUT_MS)


def unfilled_required(page):
    missing = []
    for element in page.locator("input[aria-required=true]").all():
        label = element.get_attribute("aria-label") or ""
        empty_dropdown = "value is not selected" in label
        empty_text = "with value" not in label and not element.input_value()
        if empty_dropdown or empty_text:
            missing.append(label.split(" value")[0])
    return missing


def fill_form(page, ticket):
    page.fill("#smax-basic-form-0-DisplayLabel", ticket["title"])
    type_justification(page, ticket["justification"])
    for label in ("Urgency", "Impact"):
        pick(page, label, ticket["dropdowns"][label])
    for label in ("Requester's Product", "Requester's Product Group", "Requester's Function", "Datacenter Location"):
        pick(page, label, ticket["dropdowns"][label])
    pick(page, "Domain Services Options", ticket["dropdowns"]["Domain Services Options"])
    pick(page, "Domain Name", ticket["dropdowns"]["Domain Name"])
    pick(page, "Select Action", ticket["dropdowns"]["Select Action"])
    pick(page, "Request Service On", ticket["dropdowns"]["Request Service On"])
    page.locator('input[aria-label^="Account Name"]').first.fill(ticket["account_name"])


def preview(ticket):
    log.info("Title: %s", ticket["title"])
    for label in REQUIRED_DROPDOWNS:
        log.info("%s: %s", label, ticket["dropdowns"][label])
    log.info("Account Name: %s", ticket["account_name"])
    log.info("Business justification:\n%s", ticket["justification"])


def open_requests_tab(page, url, state):
    page.goto(url, wait_until="load")
    wait_for_portal(page)
    page.get_by_text("Requests", exact=True).first.click()
    page.wait_for_selector("text=Track all your requests", timeout=RENDER_TIMEOUT_MS)
    page.get_by_role("tab", name=re.compile(f"^{state.capitalize()}\\b")).click()
    page.wait_for_timeout(6000)


def list_requests(page, url, state):
    states = ("open", "closed") if state == "all" else (state,)
    found = []
    for current in states:
        open_requests_tab(page, url, current)
        for number, title, kind in REQUEST_ROW.findall(page.inner_text("body")):
            found.append((number, title.strip(), current, kind.strip()))
    return found


def open_request_numbers(page, url, title):
    return {number for number, found, _state, _kind in list_requests(page, url, "open") if found == title}


def submit(page, url, ticket, earlier):
    page.get_by_role("button", name="Submit", exact=True).click()
    page.wait_for_timeout(15_000)
    new = open_request_numbers(page, url, ticket["title"]) - earlier
    if new:
        return ", ".join(sorted(new))
    raise SmaxError("submitted, but no open request with that title was found; check the portal")


def legacy_email_ticket(args):
    accounts = list(zip(args.account, args.email))
    lines = [
        "Hi Windows team,",
        "Some accounts in the Infra.mms domain are still associated with a legacy @microfocus.com email address.",
        "Our internal system invites users by their OpenText email, and the invitation fails for any user whose AD account still carries the legacy address.",
        "Affected accounts:",
        *[f"- {account}: {email}" for account, email in accounts],
        "Please update the email (mail and UPN/proxy addresses as appropriate) on these accounts to the OpenText address, and check Infra.mms for other accounts with the same legacy address.",
    ]
    dropdowns = dict(REQUESTER_DEFAULTS)
    for label, flag in FIELD_FLAGS.items():
        override = getattr(args, flag.lstrip("-").replace("-", "_"))
        if override:
            dropdowns[label] = override
    return {
        "title": args.title or "Infra.mms AD accounts still tied to legacy @microfocus.com email",
        "justification": "\n".join(lines),
        "dropdowns": dropdowns,
        "account_name": "; ".join(account for account, _ in accounts),
    }


def run_legacy_email(page, url, args):
    ticket = legacy_email_ticket(args)
    earlier = set() if args.draft else open_request_numbers(page, url, ticket["title"])
    open_offering(page, url)
    fill_form(page, ticket)
    missing = unfilled_required(page)
    if missing:
        raise SmaxError(f"required fields still empty: {missing}")
    DRAFT_SHOT.parent.mkdir(exist_ok=True)
    page.screenshot(path=str(DRAFT_SHOT), full_page=True)
    preview(ticket)
    if args.draft:
        log.info("Draft only; nothing submitted. Screenshot: %s. Re-run without --draft to file it.", DRAFT_SHOT)
        return
    log.info("Submitted as request %s", submit(page, url, ticket, earlier))


def run_list(page, url, args):
    rows = list_requests(page, url, args.state)
    for number, title, state, kind in rows:
        log.info("%s\t%s\t%s\t%s", number, state, kind, title)
    if not rows:
        log.info("No %s requests.", args.state)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    legacy = commands.add_parser("legacy-email", help="report accounts still tied to a legacy @microfocus.com email")
    legacy.add_argument("--account", action="append", required=True, help="AD account name; repeat per account")
    legacy.add_argument("--email", action="append", required=True, help="its legacy email; repeat per account")
    legacy.add_argument("--title")
    for flag in FIELD_FLAGS.values():
        legacy.add_argument(flag)
    legacy.add_argument("--draft", action="store_true", help="fill the form and stop for review instead of submitting")
    listing = commands.add_parser("list", help="list your requests")
    listing.add_argument("--state", choices=("open", "closed", "all"), default="open")
    return parser


def main(argv=None):
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    if args.command == "legacy-email" and len(args.account) != len(args.email):
        log.error("pass --account and --email the same number of times")
        return 2
    try:
        url, user, password = read_env("SMAX_URL"), read_env("SMAX_USER"), read_env("SMAX_PWD")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_context(viewport={"width": 1400, "height": 1600}).new_page()
            try:
                login(page, url, user, password)
                (run_legacy_email if args.command == "legacy-email" else run_list)(page, url, args)
            finally:
                browser.close()
    except SmaxError as error:
        log.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
