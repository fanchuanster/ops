import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sync


def git(folder, *arguments):
    return subprocess.run(["git", "-C", str(folder), *arguments], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def macs(tmp_path, monkeypatch):
    for name in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{name}_NAME", "test")
        monkeypatch.setenv(f"GIT_{name}_EMAIL", "test@example.com")
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(tmp_path, "clone", "-q", "origin.git", "first")
    (tmp_path / "first" / "note.md").write_text("start\n")
    git(tmp_path / "first", "add", "-A")
    git(tmp_path / "first", "commit", "-q", "-m", "start")
    git(tmp_path / "first", "push", "-q", "-u", "origin", "HEAD:main")
    git(tmp_path, "clone", "-q", "origin.git", "second")

    def synchronize(name):
        monkeypatch.setattr(sync, "STORE", tmp_path / name)
        sync.main([])

    return tmp_path, synchronize


def test_a_note_reaches_the_other_mac(macs):
    folder, synchronize = macs
    (folder / "first" / "new.md").write_text("hello\n")
    synchronize("first")
    synchronize("second")
    assert (folder / "second" / "new.md").read_text() == "hello\n"


def test_different_notes_from_both_macs_are_kept(macs):
    folder, synchronize = macs
    (folder / "first" / "a.md").write_text("a\n")
    (folder / "second" / "b.md").write_text("b\n")
    synchronize("first")
    synchronize("second")
    synchronize("first")
    assert (folder / "first" / "b.md").exists() and (folder / "second" / "a.md").exists()


def test_a_conflict_is_reported_and_keeps_both_versions(macs):
    folder, synchronize = macs
    (folder / "first" / "note.md").write_text("first\n")
    (folder / "second" / "note.md").write_text("second\n")
    synchronize("first")
    with pytest.raises(sync.Stopped, match="note.md"):
        synchronize("second")
    assert (folder / "second" / "note.md").read_text() == "second\n"
    assert git(folder / "second", "show", "origin/main:note.md") == "first\n"
    assert git(folder / "second", "status", "--porcelain") == ""


def test_without_a_connection_the_change_waits(macs):
    folder, synchronize = macs
    (folder / "first" / "later.md").write_text("later\n")
    (folder / "origin.git").rename(folder / "away.git")
    with pytest.raises(sync.Stopped, match="saved here"):
        synchronize("first")
    (folder / "away.git").rename(folder / "origin.git")
    synchronize("first")
    synchronize("second")
    assert (folder / "second" / "later.md").exists()


def commits(folder):
    return git(folder, "rev-list", "--count", "HEAD").strip()


def test_a_note_naming_a_listed_person_is_never_committed(macs):
    folder, synchronize = macs
    first = folder / "first"
    (first / ".git" / "info" / "exclude").write_text("private-names\n")
    (first / "private-names").write_text("Kai Sample\n\n")
    (first / "tenant.md").write_text("kai sample moves in May\n")
    before = commits(first)
    with pytest.raises(sync.Stopped, match="tenant.md"):
        synchronize("first")
    assert commits(first) == before and (first / "tenant.md").exists()
    (first / "tenant.md").write_text("tenants move in on the first\n")
    synchronize("first")
    assert commits(first) != before


def test_local_folders_are_refused_even_when_not_ignored(macs):
    folder, synchronize = macs
    notes = folder / "first" / "memory" / "kj" / "local"
    notes.mkdir(parents=True)
    (notes / "suppliers.md").write_text("x\n")
    with pytest.raises(sync.Stopped, match="suppliers.md"):
        synchronize("first")


@pytest.fixture
def home(tmp_path):
    store = tmp_path / "ws" / "dev-state"
    plan = store / "planning" / "ops" / "openspec"
    plan.mkdir(parents=True)
    (plan / "config.yaml").write_text("schema: x\n")
    (store / "memory" / "ops").mkdir(parents=True)
    (tmp_path / "ws" / "ops").mkdir()
    return tmp_path, store


def test_links_replace_the_originals_and_keep_a_backup(home):
    folder, store = home
    original = folder / "ws" / "ops" / "openspec"
    original.mkdir()
    (original / "config.yaml").write_text("schema: x\n")
    sync.link(store, folder)
    sync.link(store, folder)
    assert original.is_symlink() and (original / "config.yaml").read_text() == "schema: x\n"
    assert (folder / ".dev-env-backup" / "ws" / "ops" / "openspec" / "config.yaml").exists()
    prefix = str(folder / "ws").replace("/", "-")
    assert (folder / ".claude" / "projects" / f"{prefix}-ops" / "memory").is_symlink()


def test_a_file_missing_from_dev_state_stops_the_link(home):
    folder, store = home
    original = folder / "ws" / "ops" / "openspec"
    original.mkdir()
    (original / "only-here.md").write_text("x")
    with pytest.raises(sync.Stopped, match="only-here.md"):
        sync.link(store, folder)
    assert not original.is_symlink() and (original / "only-here.md").exists()
