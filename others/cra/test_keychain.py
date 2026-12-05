import subprocess
import time
from datetime import date

import pytest

from keychain import GRID_CELLS, Grid, MissingSecret, create_vault, lock_vault, missing, read_grid, read_secret, unlock_vault, write_grid, write_secret


@pytest.fixture
def vault(tmp_path):
    path = tmp_path / "cra-test.keychain-db"
    key = create_vault(path, store_key=False)
    yield path, key
    subprocess.run(["/usr/bin/security", "delete-keychain", str(path)], capture_output=True, timeout=30)


def test_secret_round_trips_through_the_vault(vault):
    path, _ = vault
    write_secret("password", 'p@ss "word" with spaces', path)
    assert read_secret("password", path) == 'p@ss "word" with spaces'


def test_unattended_write_replaces_without_a_dialog(vault):
    path, _ = vault
    start = time.monotonic()
    write_secret("user-id", "first", path)
    write_secret("user-id", "second", path)
    assert read_secret("user-id", path) == "second"
    assert time.monotonic() - start < 10


def test_missing_item_raises_a_named_error(vault):
    path, _ = vault
    with pytest.raises(MissingSecret) as error:
        read_secret("password", path)
    assert error.value.account == "password"


def test_grid_round_trips_with_its_expiry(vault):
    path, _ = vault
    grid = Grid({cell: f"{index:03d}" for index, cell in enumerate(GRID_CELLS)}, date(2027, 7, 14))
    write_grid(grid, path)
    assert read_grid(path) == grid


def test_missing_lists_every_absent_item(vault):
    path, _ = vault
    write_secret("user-id", "someone", path)
    assert missing(path) == ["password", "grid"]


def test_locked_vault_opens_again_with_its_key(vault):
    path, key = vault
    write_secret("user-id", "someone", path)
    lock_vault(path)
    unlock_vault(key, path)
    assert read_secret("user-id", path) == "someone"


def test_absent_vault_is_reported_as_missing(tmp_path):
    with pytest.raises(MissingSecret):
        unlock_vault("unused", tmp_path / "absent.keychain-db")


def test_grid_rejects_a_wrong_cell_set():
    with pytest.raises(ValueError):
        Grid({"A1": "abc"}, date(2027, 7, 14))
