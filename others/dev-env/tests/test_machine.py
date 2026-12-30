import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import machine
from machine import Item


def said_by(action, found):
    said = []
    return action(found, said.append), said


def test_a_missing_tool_is_named_and_fails_the_check():
    tool = Item("tmux", lambda: "tmux is missing", lambda: None)
    code, said = said_by(machine.report, [tool])
    assert code == 1 and "tmux is missing" in said


def test_a_check_changes_nothing():
    changed = []
    said_by(machine.report, [Item("tmux", lambda: "tmux is missing", lambda: changed.append(1))])
    assert changed == []


def test_a_wrong_version_is_named():
    assert machine.version_problem("openspec", "2.4.1", "2.3.0") == "openspec is 2.3.0, not 2.4.1"
    assert machine.version_problem("openspec", "2.4.1", None) == "openspec is missing"
    assert machine.version_problem("specify", "1.4.2", "specify 1.4.2") is None


def test_a_clean_machine_passes_and_nothing_is_set_up_again():
    changed = []
    code, said = said_by(machine.set_up, [Item("tmux", lambda: None, lambda: changed.append(1))])
    assert (code, changed, said) == (0, [], ["everything is in place"])


def test_one_failure_does_not_stop_the_rest():
    fixed = []

    def fail():
        raise RuntimeError("no network")

    code, said = said_by(machine.set_up, [
        Item("first", lambda: "first is missing", fail),
        Item("second", lambda: None if fixed else "second is missing", lambda: fixed.append(1)),
    ])
    assert code == 1 and fixed == [1] and "  failed: no network" in said


def test_settings_are_added_without_losing_any():
    wanted = {"permissions": {"ask": ["a", "b"]}, "plugins": {"x": True}, "plain": False}
    current = {"permissions": {"ask": ["a"], "allow": ["c"]}, "theme": "dark"}
    lacking = machine.missing_settings(wanted, current)
    merged = machine.with_settings(current, lacking)
    assert merged == {"permissions": {"ask": ["a", "b"], "allow": ["c"]}, "theme": "dark", "plugins": {"x": True}, "plain": False}
    assert machine.missing_settings(wanted, merged) == {}


def test_a_folder_that_is_not_a_clone_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(machine, "WORKSPACE", tmp_path)
    (tmp_path / "ops").mkdir()
    (tmp_path / "ops" / "job").write_text("live")
    code, said = said_by(machine.set_up, [machine.repo_item("ops", "wen_dev")])
    assert code == 1 and "move it aside" in said[-2]
    assert (tmp_path / "ops" / "job").read_text() == "live"


def test_a_link_never_replaces_a_real_file(tmp_path):
    place = tmp_path / "x"
    place.write_text("mine")
    code, _ = said_by(machine.set_up, [machine.link_item("x", place, tmp_path / "target")])
    assert code == 1 and place.read_text() == "mine"
