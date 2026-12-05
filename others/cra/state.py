import fcntl
import json
import socket
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

HOME = Path(__file__).parent
STATE_FILE = HOME / "state.json"
LOCK_FILE = HOME / ".lock"
CRA_HOST = ("apps1.ams-sga.cra-arc.gc.ca", 443)


def load() -> dict:
    return json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}


def save(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def day(state: dict, key: str) -> date | None:
    value = state.get(key)
    return date.fromisoformat(value[:10]) if value else None


def record(key: str, when: date, detail: str = "") -> None:
    state = load()
    state[key] = when.isoformat()
    if detail:
        state[f"{key}_detail"] = detail
    save(state)


def online() -> bool:
    try:
        socket.create_connection(CRA_HOST, timeout=5).close()
        return True
    except OSError:
        return False


@contextmanager
def lock() -> Iterator[bool]:
    with LOCK_FILE.open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
