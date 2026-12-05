import logging
import subprocess

TITLE = "CRA"
SCRIPT = ["-e", "on run argv", "-e", "display notification (item 1 of argv) with title (item 2 of argv) sound name (item 3 of argv)", "-e", "end run"]

logger = logging.getLogger("cra.notify")


def notify(message: str, urgent: bool = False) -> None:
    logger.info("notify: %s", message)
    subprocess.run(["osascript", *SCRIPT, message, TITLE, "Sosumi" if urgent else "default"], capture_output=True)


def notify_results(new_action_letters: list[dict], new_payments: list[dict], grid_expires: str | None, failure: str | None) -> list[str]:
    messages = []
    if failure:
        messages.append(f"Sync failed: {failure}")
    for letter in new_action_letters:
        deadline = f" by {letter['deadline']}" if letter.get("deadline") else ""
        messages.append(f"{letter['type']}: {letter['action']}{deadline}")
    for payment in new_payments:
        messages.append(f"{payment['program']} {payment['amount']} on {payment['date']}")
    if grid_expires:
        messages.append(f"Passcode grid renewed, new one expires {grid_expires}")
    for message in messages:
        notify(message, urgent=bool(failure))
    return messages
