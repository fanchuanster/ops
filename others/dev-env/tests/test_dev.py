import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import dev


def test_a_third_agent_is_refused_and_names_the_two():
    with pytest.raises(dev.Refused, match="kj, ops"):
        dev.refuse_agent("tax", {"ops": "@1", "kj": "@2"})


def test_a_running_agent_can_always_be_rejoined():
    dev.refuse_agent("kj", {"ops": "@1", "kj": "@2"})


@pytest.fixture
def run(tmp_path):
    sockets = tempfile.mkdtemp(prefix="dev-", dir="/tmp")
    for repo in ("ops", "kj", "tax"):
        (tmp_path / "ws" / repo / ".git").mkdir(parents=True)
    env = {
        **os.environ,
        "DEV_WORKSPACE": str(tmp_path / "ws"),
        "DEV_STATE": str(tmp_path / "state"),
        "DEV_AGENT": "cat",
        "DEV_PRESSURE": "2",
        "TMUX_TMPDIR": sockets,
    }
    env.pop("TMUX", None)

    def start(*arguments, wait=True, **extra):
        process = subprocess.Popen([sys.executable, HERE / "dev.py", *arguments], env={**env, **extra}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if not wait:
            return process
        out, err = process.communicate(timeout=20)
        return process.returncode, out, err

    start.env = env
    yield start
    shutil.rmtree(sockets)


def test_a_second_build_is_refused_and_the_first_continues(run):
    first = run("build", "sh", "-c", "echo started; sleep 2; echo finished", wait=False)
    assert first.stdout.readline() == "started\n"
    code, _, error = run("build", "true")
    assert code == 1 and "already running: sh -c" in error
    assert first.communicate(timeout=20)[0] == "finished\n"
    assert run("build", "true")[0] == 0


def test_a_build_keeps_its_exit_code(run):
    assert run("build", "sh", "-c", "exit 7")[0] == 7


def test_critical_pressure_refuses_a_build(run):
    code, _, error = run("build", "true", DEV_PRESSURE="4")
    assert code == 1 and "critical" in error


@pytest.fixture
def host(run):
    if not shutil.which("tmux"):
        pytest.skip("needs tmux")
    server = subprocess.Popen(["tmux", "-D"], env=run.env)
    for _ in range(50):
        if subprocess.run(["tmux", "show-options", "-s"], env=run.env, capture_output=True).returncode == 0:
            break
        time.sleep(0.1)
    yield run
    subprocess.run(["tmux", "kill-server"], env=run.env, capture_output=True)
    server.wait(timeout=10)


def windows(run):
    listed = subprocess.run(["tmux", "list-windows", "-a", "-F", "#{window_name} #{pane_pid}"], env=run.env, capture_output=True, text=True)
    return dict(line.split() for line in listed.stdout.splitlines())


def test_agents_open_rejoin_and_stop_at_two(host):
    assert host("ops")[0] == 0 and host("kj")[0] == 0
    before = windows(host)
    assert host("ops")[0] == 0
    assert windows(host) == before and set(before) == {"ops", "kj"}
    code, _, error = host("tax")
    assert code == 1 and "kj, ops" in error
    assert host()[1] == "kj\nops\n"


def test_a_closed_agent_makes_room(host):
    host("ops")
    host("kj")
    os.kill(int(windows(host)["ops"]), 9)
    for _ in range(50):
        if "ops" not in windows(host):
            break
        time.sleep(0.1)
    assert host("tax")[0] == 0


def test_critical_pressure_refuses_a_new_agent(host):
    code, _, error = host("ops", DEV_PRESSURE="4")
    assert code == 1 and "critical" in error


def test_no_session_host_means_no_agent(run):
    if not shutil.which("tmux"):
        pytest.skip("needs tmux")
    code, _, error = run("ops")
    assert code == 1 and "session host" in error
