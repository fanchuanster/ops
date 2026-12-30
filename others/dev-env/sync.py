import filecmp
import os
import socket
import subprocess
from pathlib import Path

HOME = Path.home()
STORE = Path(os.environ.get("DEV_STORE", HOME / "ws" / "dev-state"))
PLANNING_FOLDERS = ("openspec", "specs", ".specify", ".agents")
USAGE = """usage:
  dev sync         share this Mac's changes and take the other Mac's
  dev sync link    replace the original folders with links into dev-state
"""


class Stopped(Exception):
    pass


def git(*arguments):
    return subprocess.run(["git", "-C", str(STORE), *arguments], capture_output=True, text=True)


def need(result, message):
    if result.returncode != 0:
        raise Stopped(f"{message}\n{result.stderr.strip()}")
    return result.stdout


def private_files(staged, names, read):
    named = [name.lower() for name in names if name.strip()]
    found = []
    for path in staged:
        kept_local = path == "private-names" or "local" in Path(path).parts[:-1]
        if kept_local or any(name in f"{path}\n{read(path)}".lower() for name in named):
            found.append(path)
    return found


def refuse_private_files():
    staged = need(git("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z"), "could not list the changes").split("\0")
    listed = STORE / "private-names"
    names = listed.read_text().splitlines() if listed.exists() else []
    found = private_files(filter(None, staged), names, lambda path: git("show", f":{path}").stdout)
    if not found:
        return
    need(git("reset", "-q"), "could not undo the recording")
    raise Stopped("these hold details of real people; move them to a local folder. Nothing was sent:\n" + "\n".join(found))


def synchronize():
    need(git("rev-parse", "--git-dir"), f"{STORE} is not a repository")
    need(git("add", "-A"), "could not record the changes")
    refuse_private_files()
    if git("diff", "--cached", "--quiet").returncode != 0:
        need(git("commit", "-q", "-m", f"Sync from {socket.gethostname().split('.')[0]}"), "could not record the changes")
    need(git("fetch", "-q", "origin"), "mini2 can't be reached; your changes are saved here and will go with the next sync")
    if git("rebase", "-q", "@{upstream}").returncode != 0:
        conflicts = git("diff", "--name-only", "--diff-filter=U").stdout.split("\n")
        git("rebase", "--abort")
        raise Stopped("changed on both Macs, nothing was merged or lost:\n" + "\n".join(filter(None, conflicts))
                      + f"\nMerge them with: git -C {STORE} pull --rebase")
    need(git("push", "-q", "origin", "HEAD"), "could not send the changes; run dev sync again")
    print("in sync")


def links(store, home):
    found = {home / ".claude" / "CLAUDE.md": store / "claude" / "CLAUDE.md"}
    workspace = home / "ws"
    prefix = str(workspace).replace("/", "-")
    for folder in sorted((store / "memory").glob("*")):
        project = prefix if folder.name == "ws" else f"{prefix}-{folder.name}"
        found[home / ".claude" / "projects" / project / "memory"] = folder
    for repo in sorted((store / "planning").glob("*")):
        for name in PLANNING_FOLDERS:
            if (repo / name).exists():
                found[workspace / repo.name / name] = repo / name
    return found


def files_under(path):
    if path.is_file():
        return {Path(".")}
    return {item.relative_to(path) for item in path.rglob("*") if item.is_symlink() or not item.is_dir()}


def missing_from_store(original, stored):
    def differs(name):
        first, second = original / name, stored / name
        if first.is_symlink() or second.is_symlink():
            return not (first.is_symlink() and second.is_symlink() and os.readlink(first) == os.readlink(second))
        return not second.exists() or not filecmp.cmp(first, second, shallow=False)

    return sorted(str(name) for name in files_under(original) if name.name != ".DS_Store" and differs(name))


def link_problem(location, target):
    if location.is_symlink() and location.resolve() == target.resolve():
        return None
    return f"{location} is not linked to dev-state"


def link(store, home):
    backup = home / ".dev-env-backup"
    waiting = {place: target for place, target in links(store, home).items() if link_problem(place, target)}
    for place, target in waiting.items():
        if place.is_symlink():
            raise Stopped(f"{place} is already a link to somewhere else")
        if (backup / place.relative_to(home)).exists() and place.exists():
            raise Stopped(f"a backup of {place} already exists in {backup}")
        if place.exists() and missing_from_store(place, target):
            raise Stopped(f"{place} has files that dev-state lacks:\n" + "\n".join(missing_from_store(place, target)))
    for place, target in waiting.items():
        if place.exists():
            saved = backup / place.relative_to(home)
            saved.parent.mkdir(parents=True, exist_ok=True)
            place.rename(saved)
        place.parent.mkdir(parents=True, exist_ok=True)
        place.symlink_to(target)
        print(f"linked {place}")


def main(arguments):
    if not arguments:
        return synchronize()
    if arguments == ["link"]:
        return link(STORE, HOME)
    raise Stopped(USAGE)

