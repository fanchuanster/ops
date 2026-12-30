# Working on mini2

Work runs on mini2 and the MacBook is only its screen. Closing the laptop or losing the connection
stops nothing: reconnect and the same session is there.

mini2 also serves every live site on 8 GB of memory, so `dev` allows two agents and one build at a
time, and refuses to start either when memory is critical. A command typed without `dev` skips
these limits.

## Every day

From the MacBook, over Tailscale:

```bash
mosh mini2 -- tmux attach
```

If mosh can't connect, use `ssh -t mini2 tmux attach`. When nothing is open yet, connect with
`mosh mini2` and start an agent:

```bash
dev ops                  # open the agent for ~/ws/ops, or return to it
dev ops --continue       # open it with the last conversation
dev                      # list the running agents
dev build npm run build  # one build at a time, at low priority
dev sync                 # share memory and plans with the MacBook
```

In tmux, `Ctrl-b d` leaves everything running and `Ctrl-b w` lists the windows. After mini2
restarts, the agents are gone but their conversations are not: use `dev <repo> --continue`.

Push code often. If mini2 is down, the MacBook has its own clones.

## Credentials

Sign in to OpenBao only for a deploy, and sign out after it. Signing out cancels the token:

```bash
~/ws/ops/others/openbao/login.sh
~/ws/ops/others/openbao/logout.sh
```

An agent here runs as the user who controls the live containers. Claude asks before `docker` and
`colima` commands, which prevents accidents but is not a security barrier.

Tax letters, investment records and client records stay on the MacBook: mini2's disk is not
encrypted, because it has to restart without anyone there to type a password.

## Shared context

`~/ws/dev-state` holds what the source repositories must not: `claude/CLAUDE.md`, Claude's memory in
`memory/<repo>`, and the OpenSpec and Spec Kit folders in `planning/<repo>`. Its origin is
`~/git/dev-state.git` on mini2, reached over Tailscale, so no third party has a copy.

```bash
git clone mini2:git/dev-state.git ~/ws/dev-state
~/ws/ops/others/dev-env/dev sync link
```

Skills, code and general knowledge belong in git. Details of real sellers, buyers, landlords and
tenants do not, in any repository, `dev-state` included. Keep them in `~/Documents/Rentals`, or in
`memory/<repo>/local/`, which git ignores; they stay on the Mac they were written on. List people's
names, one a line, in `~/ws/dev-state/private-names`, also ignored: `dev sync` then refuses to
record a file that mentions one. It can only catch names on that list.

`dev sync link` replaces the original folders with links. It first checks that `dev-state` has every
file, and keeps the originals in `~/.dev-env-backup`. When both Macs changed the same file,
`dev sync` merges nothing and names the file.

## Set up or check mini2

`setup.sh --check` changes nothing and names what is missing. `setup.sh` fixes what it can and is
safe to run again; lines with an arrow need the owner. It leaves existing folders alone.

```bash
~/ws/ops/others/dev-env/setup.sh --check
```

Node is not installed from Homebrew: the market-digest job would start using it. The Playwright
server is left out because every agent would start its own copy, and the `cra` skill because its
sign-in lives on the MacBook. Live jobs run from `~/srv`, never from the clones in `~/ws`.

## Every month, at home

macOS updates don't install by themselves, so that mini2 never restarts during a trip. Install them
and check that the sites and `dev` come back:

```bash
softwareupdate --list
sudo softwareupdate --install --all --restart
```
