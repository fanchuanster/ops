import json
import secrets
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

SERVICE = "cra-companion"
SECURITY = "/usr/bin/security"
NOT_FOUND_EXIT = 44
CALL_TIMEOUT_SECONDS = 30
OWNER_TIMEOUT_SECONDS = 180
VAULT_FILE = Path.home() / "Library/Keychains/cra-companion.keychain-db"
VAULT_KEY_ACCOUNT = "vault-key"
GRID_CELLS = tuple(f"{column}{row}" for row in range(1, 6) for column in "ABCDE")


class KeychainLocked(Exception):
    def __init__(self):
        super().__init__("a keychain is locked or waiting on a dialog; unlock it and run /cra again")


class MissingSecret(Exception):
    def __init__(self, account: str):
        super().__init__(f"Keychain item {SERVICE}/{account} is missing; run /cra setup")
        self.account = account


@dataclass(frozen=True)
class Grid:
    cells: dict[str, str]
    expires: date

    def __post_init__(self):
        if set(self.cells) != set(GRID_CELLS):
            raise ValueError("a passcode grid has exactly the 25 cells A1 to E5")

    def to_json(self) -> str:
        return json.dumps({"cells": self.cells, "expires": self.expires.isoformat()}, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "Grid":
        raw = json.loads(text)
        return cls(raw["cells"], date.fromisoformat(raw["expires"]))


def security(args: list[str], stdin: str | None = None, timeout: int = CALL_TIMEOUT_SECONDS) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([SECURITY, *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise KeychainLocked() from error


def interactive(command: str, timeout: int = CALL_TIMEOUT_SECONDS) -> None:
    result = security(["-i"], command + "\n", timeout)
    if result.returncode != 0 or "error" in (result.stdout + result.stderr).lower():
        raise RuntimeError(f"security refused: {command.split()[0]}")


def keychain_args(keychain: Path | None) -> list[str]:
    return [str(keychain)] if keychain else []


def read(account: str, service: str = SERVICE, keychain: Path | None = None) -> str:
    result = security(["find-generic-password", "-s", service, "-a", account, "-w", *keychain_args(keychain)])
    if result.returncode == NOT_FOUND_EXIT:
        raise MissingSecret(account)
    result.check_returncode()
    return result.stdout.rstrip("\n")


def delete(account: str, service: str = SERVICE, keychain: Path | None = None) -> None:
    security(["delete-generic-password", "-s", service, "-a", account, *keychain_args(keychain)])


def write(account: str, secret: str, service: str = SERVICE, keychain: Path | None = None, timeout: int = CALL_TIMEOUT_SECONDS) -> None:
    delete(account, service, keychain)
    target = f" {keychain}" if keychain else ""
    interactive(f"add-generic-password -s {service} -a {account} -T {SECURITY} -X {secret.encode().hex()}{target}", timeout)


def unlock_vault(key: str | None = None, vault: Path | None = None) -> Path:
    vault = vault or VAULT_FILE
    if not vault.exists():
        raise MissingSecret("vault")
    interactive(f"unlock-keychain -p {key or read(VAULT_KEY_ACCOUNT)} {vault}")
    security(["set-keychain-settings", str(vault)])
    return vault


def lock_vault(vault: Path | None = None) -> None:
    security(["lock-keychain", str(vault or VAULT_FILE)])


def create_vault(vault: Path | None = None, store_key: bool = True) -> str:
    vault = vault or VAULT_FILE
    key = secrets.token_hex(32)
    if vault.exists():
        security(["delete-keychain", str(vault)])
    interactive(f"create-keychain -p {key} {vault}")
    if store_key:
        write(VAULT_KEY_ACCOUNT, key, timeout=OWNER_TIMEOUT_SECONDS)
    unlock_vault(key, vault)
    return key


def read_secret(account: str, vault: Path | None = None) -> str:
    return read(account, keychain=vault or VAULT_FILE)


def write_secret(account: str, secret: str, vault: Path | None = None) -> None:
    write(account, secret, keychain=vault or VAULT_FILE)


def read_grid(vault: Path | None = None) -> Grid:
    return Grid.from_json(read_secret("grid", vault))


def write_grid(grid: Grid, vault: Path | None = None) -> None:
    write_secret("grid", grid.to_json(), vault)
    if read_grid(vault) != grid:
        raise RuntimeError("the stored passcode grid does not match what was written")


def missing(vault: Path | None = None) -> list[str]:
    absent = []
    for account in ("user-id", "password", "grid"):
        try:
            read_secret(account, vault)
        except MissingSecret:
            absent.append(account)
    return absent
