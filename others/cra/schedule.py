import logging
import os
import plistlib
import subprocess
from datetime import date, timedelta
from pathlib import Path

from rules import RENEWAL_WINDOW_DAYS

HOME = Path(__file__).parent
PYTHON = HOME / ".venv/bin/python"
SCRIPT = HOME / "cra_sync.py"
LOG_FILE = HOME / "renewal.log"
AGENTS_DIR = Path.home() / "Library/LaunchAgents"
WATCHER = "local.cra-companion.renewal-watch"
DAILY = "local.cra-companion.renewal-daily"
RUN_HOUR = 10

logger = logging.getLogger("cra.schedule")


def window_start(expires: date) -> date:
    return expires - timedelta(days=RENEWAL_WINDOW_DAYS)


def agent(label: str, when: dict) -> dict:
    return {
        "Label": label,
        "ProgramArguments": [str(PYTHON), str(SCRIPT), "renew"],
        "WorkingDirectory": str(HOME),
        "StartCalendarInterval": when,
        "StandardOutPath": str(LOG_FILE),
        "StandardErrorPath": str(LOG_FILE),
        "ProcessType": "Background",
    }


def watcher_plist(expires: date) -> dict:
    start = window_start(expires)
    return agent(WATCHER, {"Month": start.month, "Day": start.day, "Hour": RUN_HOUR, "Minute": 0})


def daily_plist() -> dict:
    return agent(DAILY, {"Hour": RUN_HOUR, "Minute": 0})


def plist_path(label: str, directory: Path = AGENTS_DIR) -> Path:
    return directory / f"{label}.plist"


def launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def load(label: str, content: dict, directory: Path = AGENTS_DIR) -> None:
    path = plist_path(label, directory)
    directory.mkdir(parents=True, exist_ok=True)
    if path.exists() and plistlib.loads(path.read_bytes()) == content:
        return
    launchctl("bootout", f"gui/{os.getuid()}", str(path))
    path.write_bytes(plistlib.dumps(content))
    result = launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
    if result.returncode != 0:
        raise RuntimeError(f"launchctl could not load {label}: {result.stderr.strip()}")
    logger.info("scheduled %s", label)


def unload(label: str, directory: Path = AGENTS_DIR) -> None:
    path = plist_path(label, directory)
    if not path.exists():
        return
    launchctl("bootout", f"gui/{os.getuid()}", str(path))
    path.unlink()
    logger.info("removed %s", label)


def settle(expires: date) -> None:
    unload(DAILY)
    load(WATCHER, watcher_plist(expires))
    logger.info("next renewal window opens %s", window_start(expires))


def open_window() -> None:
    load(DAILY, daily_plist())


def remove_all() -> None:
    unload(DAILY)
    unload(WATCHER)
