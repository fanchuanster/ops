import fcntl
import os
import subprocess
import sys
from pathlib import Path

import sync

HOME = Path.home()
WORKSPACE = Path(os.environ.get("DEV_WORKSPACE", HOME / "ws"))
STATE = Path(os.environ.get("DEV_STATE", HOME / ".cache" / "dev-env"))
AGENT_COMMAND = os.environ.get("DEV_AGENT", "claude")
SESSION = "dev"
AGENT_LIMIT = 2
CRITICAL_PRESSURE = 4
USAGE = """usage:
  dev                      show the running agents
  dev <repo> [arguments]   open or rejoin the agent for ~/ws/<repo>
  dev build <command>      run one build at low priority
  dev sync                 share memory and plans with the other Mac
  dev sync link            replace the original folders with links into dev-state
"""


class Refused(Exception):
    pass


def refuse_agent(repo, running):
    if repo in running or len(running) < AGENT_LIMIT:
        return
    raise Refused(f"already running {len(running)} agents: {', '.join(sorted(running))}. Close one first.")


def refuse_under_pressure(level):
    if level >= CRITICAL_PRESSURE:
        raise Refused("memory pressure is critical; close something first")


def pressure_level():
    if "DEV_PRESSURE" in os.environ:
        return int(os.environ["DEV_PRESSURE"])
    result = subprocess.run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True)
    if result.returncode != 0:
        raise Refused("can't read the memory pressure of this machine")
    return int(result.stdout)


def tmux(*arguments):
    return subprocess.run(["tmux", *arguments], capture_output=True, text=True)


def running_agents():
    listed = tmux("list-windows", "-a", "-F", "#{@agent}\t#{window_id}")
    rows = (line.split("\t") for line in listed.stdout.splitlines())
    return {repo: window for repo, window in rows if repo}


def need_server():
    if tmux("show-options", "-s").returncode != 0:
        raise Refused("the session host is not running; run setup.sh on this machine")


def lock(name):
    STATE.mkdir(parents=True, exist_ok=True)
    held = open(STATE / f"{name}.lock", "a+")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return held


def open_window(repo, arguments):
    folder = WORKSPACE / repo
    if not (folder / ".git").exists():
        raise Refused(f"{folder} is not a repository")
    start = ["new-window", "-t", f"{SESSION}:"] if tmux("has-session", "-t", f"={SESSION}").returncode == 0 else ["new-session", "-d", "-s", SESSION]
    created = tmux(*start, "-P", "-F", "#{window_id}", "-n", repo, "-c", str(folder), AGENT_COMMAND, *arguments)
    if created.returncode != 0:
        raise Refused(created.stderr.strip())
    window = created.stdout.strip()
    tmux("set-option", "-w", "-t", window, "@agent", repo)
    tmux("set-option", "-w", "-t", window, "automatic-rename", "off")
    return window


def agent(repo, arguments):
    need_server()
    try:
        held = lock("agents")
    except BlockingIOError:
        raise Refused("another agent is being opened; try again")
    with held:
        running = running_agents()
        refuse_agent(repo, running)
        if repo in running and arguments:
            raise Refused(f"{repo} is already running; rejoin it with: dev {repo}")
        if repo not in running:
            refuse_under_pressure(pressure_level())
        window = running.get(repo) or open_window(repo, arguments)
    tmux("select-window", "-t", window)
    if not sys.stdout.isatty() or "TMUX" in os.environ:
        return 0
    os.execvp("tmux", ["tmux", "attach-session", "-t", f"={SESSION}"])


def build(command):
    if not command:
        raise Refused(USAGE)
    refuse_under_pressure(pressure_level())
    try:
        held = lock("build")
    except BlockingIOError:
        raise Refused(f"a build is already running: {(STATE / 'build.lock').read_text().strip()}")
    with held:
        held.truncate(0)
        held.write(" ".join(command))
        held.flush()
        return subprocess.run(["nice", "-n", "10", *command]).returncode


def show():
    need_server()
    for repo in sorted(running_agents()):
        print(repo)
    return 0


def main(arguments):
    if not arguments:
        return show()
    if arguments[0] in ("-h", "--help"):
        print(USAGE, end="")
        return 0
    if arguments[0] == "build":
        return build(arguments[1:])
    if arguments[0] == "sync":
        return sync.main(arguments[1:])
    return agent(arguments[0], arguments[1:])


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Refused as refusal:
        sys.exit(f"dev: {refusal}")
    except sync.Stopped as reason:
        sys.exit(f"dev sync: {reason}")
    except KeyboardInterrupt:
        sys.exit(130)
