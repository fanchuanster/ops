import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import sync

HERE = Path(__file__).resolve().parent
HOME = Path.home()
WORKSPACE = HOME / "ws"
LOCAL_BIN = HOME / ".local" / "bin"
BREW = Path("/opt/homebrew/bin/brew")
OPENSPEC_VERSION = "2.4.1"
SPECKIT_VERSION = "1.4.2.dev0"
SPECKIT_COMMIT = "e210504aa09c9273a38bba665b12b8088468c96f"
BREW_TOOLS = ("tmux", "mosh", "uv", "gh")
REPOS = {"ops": "wen_dev", "kj": "wen_dev", "tax": "wen_dev", "uberx": "wen_dev", "agent-vault": "main"}
GITHUB = "git@github.com:fanchuanster/{}.git"
SKILLS = {
    "gemini-bill": "ops/others/gemini-billing/skills/gemini-bill",
    "rednote": "ops/others/rednote/skills/rednote",
    "rednote-style": "ops/others/rednote/skills/rednote-style",
    "rental": "ops/others/rental-signing/skills/rental",
    "x": "ops/others/x/skills/x",
    "ytb": "ops/others/ytb/skills/ytb",
    "ytb-style": "ops/others/ytb/skills/ytb-style",
}
MCP_SERVERS = {
    "upwork": "https://mcp.upwork.com/mcp",
    "zernio": "https://mcp.zernio.com/mcp",
    "atlassian": "https://mcp.atlassian.com/v2/mcp",
}
PATH_LINE = "export PATH=$HOME/.local/bin:/opt/homebrew/bin:$PATH"
AGENT = "com.ops.dev-sessions"
FOREIGN_JOBS = ("com.agent-vault.", "local.cra-companion.")
TAX_RECORDS = ("cra/letters", "cra/investments", "cra/.profile", "portal/portal.db")


@dataclass
class Item:
    name: str
    problem: Callable[[], Optional[str]]
    fix: Optional[Callable[[], None]] = None
    owner: str = ""


def output(*command):
    try:
        result = subprocess.run([str(part) for part in command], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def run(*command):
    subprocess.run([str(part) for part in command], check=True)


def version_problem(tool, wanted, answer):
    if answer is None:
        return f"{tool} is missing"
    found = answer.split()[-1] if answer else ""
    return None if found == wanted else f"{tool} is {found}, not {wanted}"


def missing_settings(wanted, current):
    lacking = {}
    for key, value in wanted.items():
        have = current.get(key)
        if isinstance(value, dict):
            inner = missing_settings(value, have if isinstance(have, dict) else {})
            if inner or have is None:
                lacking[key] = inner
        elif isinstance(value, list):
            extra = [entry for entry in value if entry not in (have or [])]
            if extra:
                lacking[key] = extra
        elif have != value:
            lacking[key] = value
    return lacking


def with_settings(current, lacking):
    merged = dict(current)
    for key, value in lacking.items():
        have = merged.get(key)
        if isinstance(value, dict):
            merged[key] = with_settings(have if isinstance(have, dict) else {}, value)
        elif isinstance(value, list):
            merged[key] = (have or []) + value
        else:
            merged[key] = value
    return merged


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def link_item(name, place, target):
    def problem():
        if place.is_symlink() and os.readlink(place) == str(target):
            return None
        return f"{place} does not link to {target}"

    def fix():
        if place.is_symlink() or not place.exists():
            place.parent.mkdir(parents=True, exist_ok=True)
            place.unlink(missing_ok=True)
            place.symlink_to(target)
            return
        raise RuntimeError(f"{place} is a real file; move it first")

    return Item(name, problem, fix)


def command_item(name, path, owner):
    return Item(name, lambda: None if path.exists() else f"{path} is missing", owner=owner)


def brew_item(tool):
    path = BREW.parent / tool
    return Item(tool, lambda: None if path.exists() else f"{tool} is missing", lambda: run(BREW, "install", tool))


def repo_item(name, branch):
    folder = WORKSPACE / name
    url = GITHUB.format(name)

    def problem():
        if not folder.exists():
            return f"{folder} is missing"
        if not (folder / ".git").exists():
            return f"{folder} is not a clone; move it aside first"
        found = output("git", "-C", folder, "remote", "get-url", "origin")
        return None if found == url else f"{folder} comes from {found}"

    def fix():
        if folder.exists():
            raise RuntimeError(problem())
        run("git", "clone", "-q", url, folder)
        if output("git", "-C", folder, "branch", "--show-current") == branch:
            return
        if output("git", "-C", folder, "rev-parse", "--verify", f"origin/{branch}"):
            run("git", "-C", folder, "switch", "-q", branch)
        else:
            run("git", "-C", folder, "switch", "-q", "-c", branch)

    return Item(f"repo {name}", problem, fix)


def shell_path_item():
    place = HOME / ".zshenv"

    def problem():
        lines = place.read_text().splitlines() if place.exists() else []
        return None if PATH_LINE in lines else f"{place} does not add Homebrew"

    def fix():
        text = place.read_text() if place.exists() else ""
        separator = "" if not text or text.endswith("\n") else "\n"
        place.write_text(f"{text}{separator}{PATH_LINE}\n")

    return Item("shell path", problem, fix)


def docker_context_item():
    socket = f"unix://{HOME}/.colima/default/docker.sock"
    return Item(
        "docker context mini2",
        lambda: None if output("docker", "context", "inspect", "mini2", "-f", "{{.Endpoints.docker.Host}}") == socket else "docker context mini2 is missing or points elsewhere",
        lambda: run("docker", "context", "create", "mini2", "--docker", f"host={socket}"),
    )


def session_host_item():
    source = HERE / f"{AGENT}.plist"
    place = HOME / "Library" / "LaunchAgents" / source.name
    domain = f"gui/{os.getuid()}"

    def problem():
        if not place.exists() or place.read_bytes() != source.read_bytes():
            return f"{place} is missing or out of date"
        return None if output("launchctl", "print", f"{domain}/{AGENT}") is not None else "the session host is not loaded"

    def fix():
        subprocess.run(["launchctl", "bootout", f"{domain}/{AGENT}"], capture_output=True)
        shutil.copyfile(source, place)
        run("launchctl", "bootstrap", domain, place)

    return Item("session host", problem, fix)


def settings_item():
    place = HOME / ".claude" / "settings.json"
    wanted = read_json(HERE / "claude-settings.json")

    def problem():
        lacking = missing_settings(wanted, read_json(place))
        return f"Claude settings lack: {', '.join(lacking)}" if lacking else None

    def fix():
        current = read_json(place)
        place.write_text(json.dumps(with_settings(current, missing_settings(wanted, current)), indent=2) + "\n")

    return Item("Claude settings", problem, fix)


def mcp_item(name, url):
    return Item(
        f"MCP server {name}",
        lambda: None if read_json(HOME / ".claude.json").get("mcpServers", {}).get(name, {}).get("url") == url else f"MCP server {name} is missing",
        lambda: run("claude", "mcp", "add", "--scope", "user", "--transport", "http", name, url),
    )


def shared_context_problem():
    if not (sync.STORE / ".git").exists():
        return f"{sync.STORE} is missing"
    unlinked = [place for place, target in sync.links(sync.STORE, HOME).items() if sync.link_problem(place, target)]
    return f"not linked to dev-state: {', '.join(map(str, unlinked))}" if unlinked else None


def updates_problem():
    setting = output("defaults", "read", "/Library/Preferences/com.apple.SoftwareUpdate", "AutomaticallyInstallMacOSUpdates")
    return None if setting == "0" else "macOS updates install by themselves"


def foreign_jobs_problem():
    listed = output("launchctl", "list")
    if listed is None:
        return "can't list the scheduled jobs"
    found = [line.split()[-1] for line in listed.splitlines() if line.split()[-1].startswith(FOREIGN_JOBS)]
    return f"jobs of another machine are loaded: {', '.join(found)}" if found else None


def tax_records_problem():
    found = [name for name in TAX_RECORDS if (WORKSPACE / "tax" / name).exists()]
    return f"tax records are on this machine: {', '.join(found)}" if found else None


def items():
    node_bin = HOME / ".local" / "opt" / "node" / "bin"
    return [
        command_item("command line tools", Path("/Library/Developer/CommandLineTools/usr/bin/git"), "xcode-select --install"),
        command_item("Homebrew", BREW, "install it from https://brew.sh"),
        shell_path_item(),
        *(brew_item(tool) for tool in BREW_TOOLS if tool != "mosh"),
        Item("mosh", lambda: None if (BREW.parent / "mosh-server").exists() else "mosh is missing", lambda: run(BREW, "install", "mosh")),
        *(link_item(tool, LOCAL_BIN / tool, node_bin / tool) for tool in ("node", "npm", "npx")),
        Item("openspec", lambda: version_problem("openspec", OPENSPEC_VERSION, output(LOCAL_BIN / "openspec", "--version")),
             lambda: run(LOCAL_BIN / "npm", "install", "-g", "--prefix", HOME / ".local", f"@fission-ai/openspec@{OPENSPEC_VERSION}")),
        Item("specify", lambda: version_problem("specify", SPECKIT_VERSION, output(LOCAL_BIN / "specify", "--version")),
             lambda: run(BREW.parent / "uv", "tool", "install", "--force", "specify-cli", "--from", f"git+https://github.com/github/spec-kit.git@{SPECKIT_COMMIT}")),
        Item("GitHub sign-in", lambda: None if output(BREW.parent / "gh", "auth", "status") is not None else "not signed in to GitHub", owner="gh auth login"),
        Item("git identity", lambda: None if output("git", "config", "--global", "user.email") else "git has no name and email",
             owner="git config --global user.name ... and user.email ..."),
        *(repo_item(name, branch) for name, branch in REPOS.items()),
        docker_context_item(),
        session_host_item(),
        link_item("dev command", LOCAL_BIN / "dev", WORKSPACE / "ops" / "others" / "dev-env" / "dev"),
        *(link_item(f"skill {name}", HOME / ".claude" / "skills" / name, WORKSPACE / path) for name, path in SKILLS.items()),
        settings_item(),
        *(mcp_item(name, url) for name, url in MCP_SERVERS.items()),
        Item("shared context", shared_context_problem, owner="see Shared context in the README"),
        Item("macOS updates", updates_problem,
             owner="sudo defaults write /Library/Preferences/com.apple.SoftwareUpdate AutomaticallyInstallMacOSUpdates -bool false"),
        Item("scheduled jobs", foreign_jobs_problem, owner="unload them with launchctl bootout"),
        Item("OpenBao sign-in", lambda: "signed in to OpenBao" if (HOME / ".vault-token").exists() else None, owner="others/openbao/logout.sh"),
        Item("tax records", tax_records_problem, owner="keep them on the MacBook"),
    ]


def report(found, say=print):
    problems = [(item, item.problem()) for item in found]
    problems = [(item, problem) for item, problem in problems if problem]
    for item, problem in problems:
        say(f"{problem}" + (f"  ->  {item.owner}" if item.owner else ""))
    say("everything is in place" if not problems else f"{len(problems)} to fix")
    return 1 if problems else 0


def set_up(found, say=print):
    for item in found:
        if not item.fix or not item.problem():
            continue
        say(f"setting up {item.name}")
        try:
            item.fix()
        except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
            say(f"  failed: {error}")
    return report(found, say)


def main(arguments):
    if arguments not in ([], ["--check"]):
        sys.exit("usage: setup.sh [--check]")
    os.environ["PATH"] = f"{LOCAL_BIN}:/opt/homebrew/bin:{os.environ['PATH']}"
    if output("scutil", "--get", "LocalHostName") != "mini2":
        sys.exit("setup.sh is for mini2 only")
    return report(items()) if arguments else set_up(items())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
