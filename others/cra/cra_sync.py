import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

import keychain
import schedule
from slips import read_slips
import state
from browser import DEFAULT_PORT, Session, chrome, port_open
from account import read_summary
from grid_page import GridPageError, generate_new_grid, open_grid_page, read_grid
from ledger import Ledger
from mail import LETTERS_DIR, fetch_new
from notify import notify, notify_results
from redact import diagnose
from rules import Gate, GateInput, cutoff, gate, renewal_due, use_headless
from summary import TFSA_NOTE, diff
from signin import WELCOME_URL_PART, Credentials, SignInError, enter_individual_account, session_alive, sign_in, sign_out

HOME = Path(__file__).parent
ENV_FILE = HOME / ".env"
DEBUG_PORT = 9333
EXPLORE_MINUTES = 20
LEDGER_FILE = LETTERS_DIR / "index.json"
SUMMARY_FILE = HOME / "summary.json"

logger = logging.getLogger("cra.sync")


def read_env() -> Credentials:
    pairs = dict(line.split("=", 1) for line in ENV_FILE.read_text(encoding="utf-8").splitlines() if "=" in line)
    return Credentials(pairs["USER"].strip(), pairs["PWD"].strip())


def keychain_credentials() -> tuple[Credentials, keychain.Grid]:
    keychain.unlock_vault()
    return Credentials(keychain.read_secret("user-id"), keychain.read_secret("password")), keychain.read_grid()


def migrate_from_login_keychain() -> keychain.Grid | None:
    try:
        user_id, password, grid_json = (keychain.read(account) for account in ("user-id", "password", "grid"))
    except keychain.MissingSecret:
        return None
    keychain.write_secret("user-id", user_id)
    keychain.write_secret("password", password)
    grid = keychain.Grid.from_json(grid_json)
    keychain.write_grid(grid)
    if keychain.read_secret("password") != password or keychain.read_secret("user-id") != user_id:
        raise RuntimeError("the vault copy does not read back; leaving the login keychain items in place")
    leftovers = []
    for account in ("user-id", "password", "grid"):
        try:
            keychain.delete(account)
        except keychain.KeychainLocked:
            leftovers.append(account)
    if leftovers:
        logger.warning("could not remove %s from the login keychain; delete cra-companion items there by hand", ", ".join(leftovers))
    return grid


def secrets_of(credentials: Credentials, grid: keychain.Grid | None) -> list[str]:
    return [credentials.user_id, credentials.password, *(grid.cells.values() if grid else [])]


def setup() -> int:
    logger.info("creating the CRA keychain; if macOS asks for your login keychain password, enter it once")
    notify("If macOS asks for your login keychain password, enter it once")
    keychain.create_vault()
    migrated = migrate_from_login_keychain()
    if migrated:
        logger.info("moved user ID, password and passcode grid (expires %s) into the CRA keychain", migrated.expires)
        return 0
    credentials = read_env()
    with chrome(visible=True) as session:
        page = session.page
        try:
            logger.info("enter the authenticator app code in the Chrome window")
            notify("Enter your authenticator app code in the CRA Chrome window")
            sign_in(page, credentials, grid=None)
            open_grid_page(page)
            grid = read_grid(page)
            keychain.write_secret("user-id", credentials.user_id)
            keychain.write_secret("password", credentials.password)
            keychain.write_grid(grid)
        except (SignInError, GridPageError) as error:
            logger.error("setup stopped: %s", error)
            diagnose(page, secrets_of(credentials, None), "setup")
            return 1
        finally:
            sign_out(page)
    if keychain.read_secret("password") != credentials.password:
        logger.error("the stored password does not read back; keeping .env")
        return 1
    ENV_FILE.unlink()
    logger.info("stored user ID, password and passcode grid (expires %s) in the CRA keychain; deleted .env", grid.expires)
    return 0


def renew_if_due(page, grid: keychain.Grid, today: date, dry_run: bool) -> str | None:
    if not renewal_due(grid.expires, today) and not dry_run:
        return None
    open_grid_page(page)
    shown = read_grid(page)
    if shown != grid:
        raise GridPageError("the grid CRA shows differs from the one in the Keychain")
    if dry_run:
        logger.info("dry run: grid expires %s, %d days away; stopping before generating", grid.expires, (grid.expires - today).days)
        return None
    fresh = generate_new_grid(page, grid)
    for attempt in (1, 2):
        try:
            keychain.write_grid(fresh)
            break
        except RuntimeError:
            logger.error("saving the new grid failed (attempt %d)", attempt)
    else:
        notify("New passcode grid could NOT be saved. Use the authenticator app to sign in.", urgent=True)
        raise GridPageError("new grid generated but not saved")
    if read_grid(page) != keychain.read_grid():
        raise GridPageError("the saved grid does not match the page")
    return fresh.expires.isoformat()


def work_while_signed_in(page, grid: keychain.Grid, today: date, since: date | None, renewal_dry_run: bool, most: int | None = None) -> dict:
    renewed = renew_if_due(page, grid, today, renewal_dry_run)
    if renewed or renewal_dry_run:
        page.goto(page.url.split("#")[0] + "#/spoe")
        page.wait_for_timeout(3000)
    enter_individual_account(page)
    base = page.url.split("#")[0]
    ledger = Ledger(LEDGER_FILE)
    added = fetch_new(page, base, ledger, cutoff(today, since), most=most)
    current = read_summary(page, base, today)
    previous = json.loads(SUMMARY_FILE.read_text(encoding="utf-8")) if SUMMARY_FILE.exists() else None
    change = diff(previous, current)
    SUMMARY_FILE.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return {"renewed": renewed, "new_letters": len(added), "summary_changed": [list(item) for item in change.changed], "new_payments": change.new_payments}


def sign_in_if_needed(session: Session, today: date, manual: bool, assume_yes: bool, last_ok_key: str, forced_headless: bool | None) -> tuple[int | None, keychain.Grid | None]:
    try:
        keychain.unlock_vault()
        absent = keychain.missing()
    except (keychain.MissingSecret, keychain.KeychainLocked) as error:
        notify(str(error), urgent=True)
        logger.error("%s", error)
        return 1, None
    if absent:
        notify(f"Missing Keychain item(s): {', '.join(absent)}. Run /cra setup.", urgent=True)
        return 1, None
    credentials, grid = keychain_credentials()
    if session.reused and session_alive(session.page):
        logger.info("reusing the open CRA session; no sign-in")
        return None, grid
    current = state.load()
    sign_ins_today = current.get("sign_ins", {}).get(today.isoformat(), 0)
    decision = gate(GateInput(today, state.online(), False, manual, state.day(current, last_ok_key), state.day(current, "last_failure"), sign_ins_today))
    if decision in (Gate.DAILY_CAP, Gate.ASK_OWNER) and assume_yes:
        decision = Gate.RUN
    if decision is not Gate.RUN:
        logger.info("not signing in: %s", decision.value)
        return (2 if decision in (Gate.ASK_OWNER, Gate.DAILY_CAP) else 0), None
    current["last_attempt"] = today.isoformat()
    current["sign_ins"] = {today.isoformat(): sign_ins_today + 1}
    state.save(current)
    headless = not session.reused and use_headless(forced_headless, state.day(current, "headless_rejected"))
    try:
        sign_in(session.page, credentials, grid)
    except SignInError as error:
        state.record("last_failure", today, str(error))
        logger.error("sign-in stopped: %s", error)
        diagnose(session.page, secrets_of(credentials, grid))
        if headless:
            state.record("headless_rejected", today)
            notify(f"CRA sign-in failed in headless Chrome: {error}. Later runs use an off-screen window; no retry today.", urgent=True)
            return 1, None
        notify(f"CRA sign-in failed: {error}. No retry today.", urgent=True)
        return 1, None
    if headless:
        state.record("headless_ok", today)
    return None, grid


def signed_in_run(today: date, manual: bool, assume_yes: bool, last_ok_key: str, work, forced_headless: bool | None = None, keep_session: bool = False) -> tuple[int, dict | None]:
    with state.lock() as held:
        if not held:
            logger.info("not signing in: %s", Gate.LOCKED.value)
            return 0, None
        if not state.online():
            logger.info("not signing in: %s", Gate.OFFLINE.value)
            return 0, None
        headless = use_headless(forced_headless, state.day(state.load(), "headless_rejected"))
        with chrome(visible=False, headless=headless) as session:
            logger.info("browser: %s", "existing session's Chrome" if session.reused else ("headless" if headless else "off-screen window"))
            code, grid = sign_in_if_needed(session, today, manual, assume_yes, last_ok_key, forced_headless)
            if code is not None:
                return code, None
            try:
                result = work(session.page, grid)
            except Exception as error:
                logger.exception("stopped after sign-in")
                diagnose(session.page, secrets_of(*keychain_credentials()))
                notify(f"CRA run failed after sign-in: {error}", urgent=True)
                sign_out(session.page)
                return 1, None
            if keep_session:
                session.keep = True
                logger.info("staying signed in; CRA ends the session after about 15 idle minutes, or run `cra_sync.py close`")
            else:
                sign_out(session.page)
        keychain.lock_vault()
        saved = state.load()
        saved[last_ok_key] = today.isoformat()
        saved["last_run"] = result
        state.save(saved)
        if result.get("renewed"):
            schedule.settle(date.fromisoformat(result["renewed"]))
            notify(f"Passcode grid renewed, new one expires {result['renewed']}")
        return 0, result


def close() -> int:
    if not port_open(DEFAULT_PORT):
        logger.info("no CRA Chrome is running")
        return 0
    with chrome(visible=False) as session:
        if WELCOME_URL_PART in session.page.url:
            sign_out(session.page)
    logger.info("signed out and closed Chrome")
    return 0


def sync(manual: bool, assume_yes: bool, renewal_dry_run: bool, since: date | None, most: int | None = None, forced_headless: bool | None = None) -> int:
    today = date.today()
    code, result = signed_in_run(today, manual, assume_yes, "last_sync_ok", lambda page, grid: work_while_signed_in(page, grid, today, since, renewal_dry_run, most), forced_headless, keep_session=manual)
    if result is None:
        return code
    logger.info("sync done: %s", json.dumps(result))
    notify_results([], result["new_payments"], None, None)
    if result["new_letters"]:
        notify(f"{result['new_letters']} new CRA letter(s) downloaded; analysis pending")
    return 0


def read_year_slips(page, year: int) -> dict:
    enter_individual_account(page)
    path = read_slips(page, year)
    return {"slips_file": str(path), "year": year}


def slips(year: int, assume_yes: bool) -> int:
    today = date.today()
    code, result = signed_in_run(today, True, assume_yes, "last_slips", lambda page, grid: read_year_slips(page, year), keep_session=True)
    if result is None:
        return code
    print(json.dumps(result))
    return 0


def renew_only(page, grid: keychain.Grid, today: date) -> dict:
    return {"renewed": renew_if_due(page, grid, today, dry_run=False)}


def renew() -> int:
    today = date.today()
    try:
        keychain.unlock_vault()
        expires = keychain.read_grid().expires
        keychain.lock_vault()
    except (keychain.MissingSecret, keychain.KeychainLocked) as error:
        notify(str(error), urgent=True)
        logger.error("%s", error)
        return 1
    if not renewal_due(expires, today):
        logger.info("grid expires %s; outside the renewal window, not contacting CRA", expires)
        schedule.settle(expires)
        return 0
    schedule.open_window()
    code, result = signed_in_run(today, False, False, "last_renewal_attempt", lambda page, grid: renew_only(page, grid, today))
    if code == 0 and result and not result.get("renewed"):
        logger.warning("signed in but no renewal happened; will try again tomorrow")
    return code


def explore() -> int:
    credentials, grid = keychain_credentials()
    with chrome(visible=True, debug_port=DEBUG_PORT) as session:
        page = session.page
        try:
            sign_in(page, credentials, grid)
        except SignInError as error:
            state.record("last_failure", date.today(), str(error))
            logger.error("explore stopped: %s", error)
            diagnose(page, secrets_of(credentials, grid), "explore")
            return 1
        logger.info("signed in; inspect on port %d for up to %d minutes, close the window to end", DEBUG_PORT, EXPLORE_MINUTES)
        try:
            page.wait_for_event("close", timeout=EXPLORE_MINUTES * 60_000)
        except Exception:
            sign_out(page)
    return 0


def report() -> int:
    ledger = Ledger(LEDGER_FILE)
    summary = json.loads(SUMMARY_FILE.read_text(encoding="utf-8")) if SUMMARY_FILE.exists() else None
    current = state.load()
    try:
        keychain.unlock_vault()
        grid_expires = keychain.read_grid().expires.isoformat()
        keychain.lock_vault()
    except (keychain.MissingSecret, keychain.KeychainLocked) as error:
        grid_expires = f"unknown: {error}"
    print(json.dumps({
        "open_actions": [{"id": digest[:12], **entry} for digest, entry in ledger.open_actions()],
        "pending_analysis": len(ledger.pending()),
        "unmatched_alerts": [alert_id for alert_id, alert in ledger.alerts.items() if not alert.get("matched")],
        "summary": summary,
        "tfsa_note": TFSA_NOTE,
        "grid_expires": grid_expires,
        "last_sync_ok": current.get("last_sync_ok"),
        "last_failure": current.get("last_failure"),
        "last_failure_detail": current.get("last_failure_detail"),
        "last_run": current.get("last_run"),
    }, indent=2))
    return 0


def pending() -> int:
    ledger = Ledger(LEDGER_FILE)
    print(json.dumps([{"id": digest, "path": str(LETTERS_DIR / entry["file"]), "title": entry["title"], "letter_date": entry["letter_date"]} for digest, entry in ledger.pending().items()], indent=2))
    return 0


def record(digest: str, analysis_json: str) -> int:
    ledger = Ledger(LEDGER_FILE)
    ledger.record_analysis(ledger.find(digest), json.loads(analysis_json), date.today())
    ledger.save()
    return 0


def done(reference: str) -> int:
    ledger = Ledger(LEDGER_FILE)
    digest = ledger.mark_done(reference)
    ledger.save()
    print(json.dumps({"id": digest, **ledger.letters[digest]}, indent=2))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CRA My Account companion")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="store CRA sign-in and the passcode grid in the Keychain; owner completes MFA")
    run = commands.add_parser("sync", help="sign in, renew the grid if due, fetch new letters and the account summary, sign out")
    run.add_argument("--manual", action="store_true", help="started by the owner: ignore the once-a-day limit")
    run.add_argument("--yes", action="store_true", help="try even though a sign-in failed today or the daily sign-in cap is reached")
    run.add_argument("--renewal-dry-run", action="store_true", help="open the grid page and stop before generating")
    window = run.add_mutually_exclusive_group()
    window.add_argument("--headless", dest="headless", action="store_true", default=None, help="force headless Chrome")
    window.add_argument("--headed", dest="headless", action="store_false", help="force an off-screen Chrome window")
    run.add_argument("--max", type=int, dest="most", help="download at most N new letters, newest first")
    run.add_argument("--since", type=date.fromisoformat, help="fetch letters dated on or after YYYY-MM-DD instead of three months back")
    commands.add_parser("explore", help="sign in and leave Chrome open on a debug port")
    commands.add_parser("renew", help="scheduled: renew the passcode grid if inside its 90-day window, then reschedule; never contacts CRA outside it")
    commands.add_parser("schedule", help="install the renewal watcher for the stored grid expiry")
    commands.add_parser("unschedule", help="remove both renewal launch agents")
    slip = commands.add_parser("slips", help="read the tax information slips CRA holds for a year into slips/<year>.txt")
    slip.add_argument("--year", type=int, required=True)
    slip.add_argument("--yes", action="store_true", help="sign in even if the daily cap is reached")
    commands.add_parser("close", help="sign out of the kept CRA session and quit its Chrome")
    commands.add_parser("report", help="print open actions, summary, grid expiry and last run as JSON, without signing in")
    commands.add_parser("pending", help="list downloaded letters still waiting for analysis")
    keep = commands.add_parser("record", help="store one letter's analysis")
    keep.add_argument("id", help="ledger id or file name prefix")
    keep.add_argument("analysis", help="JSON with type, summary, action, deadline, amount")
    finish = commands.add_parser("done", help="mark a letter's action handled")
    finish.add_argument("id", help="ledger id or file name prefix")
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    args = parse_args()
    if args.command == "setup":
        sys.exit(setup())
    if args.command == "explore":
        sys.exit(explore())
    if args.command == "renew":
        sys.exit(renew())
    if args.command == "schedule":
        keychain.unlock_vault()
        schedule.settle(keychain.read_grid().expires)
        keychain.lock_vault()
        sys.exit(0)
    if args.command == "unschedule":
        schedule.remove_all()
        sys.exit(0)
    if args.command == "slips":
        sys.exit(slips(args.year, args.yes))
    if args.command == "close":
        sys.exit(close())
    if args.command == "report":
        sys.exit(report())
    if args.command == "pending":
        sys.exit(pending())
    if args.command == "record":
        sys.exit(record(args.id, args.analysis))
    if args.command == "done":
        sys.exit(done(args.id))
    sys.exit(sync(args.manual, args.yes, args.renewal_dry_run, args.since, args.most, args.headless))


if __name__ == "__main__":
    main()
