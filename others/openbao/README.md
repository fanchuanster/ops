# OpenBao on mini2

Holds the credentials of every project. Runs through the `mini2` Docker context, at
`https://mini2.taild10afa.ts.net:8200` over Tailscale, or `https://mini2.local:8200` at home.

`.env` holds `SEAL_KEY`, which unseals the vault by itself after a reboot. **Keep a copy in a
password manager: without it neither the vault nor any snapshot can be opened.** The key also
sits in the container's settings on mini2, so whoever controls mini2's Docker can open the vault.

## Deploy

```bash
docker --context mini2 compose up -d --build
```

## First run, once

Run it in your own terminal: it prints the recovery keys and the root token once. Put them in a
password manager.

```bash
docker --context mini2 exec openbao-openbao-1 bao operator init
docker --context mini2 exec openbao-openbao-1 cat /tls/cert.pem > ca.pem
```

## Create your own login

Run it in your own terminal: it asks for the root token and a new password, and shows neither. The
login reads and changes everything under `kv/` for 50 days at a time. Run it again to change the
password or, after editing `sign_in_time`, how long a sign-in lasts. Adding projects still needs the root token.

```bash
./create-owner.sh
```

## What goes where

- `kv/general/<service>`: keys to your accounts with public services (AI, Cloudflare, email,
  payments), and anything two projects share. Every project can read all of it.
- `kv/<project>/<entry>`: what works only for that project. No other project can read it.

A project login can therefore read the Cloudflare token that creates other tokens, so never put
one on a server that serves the public. An app gets only the values its template names.

Keep `SEAL_KEY`, the recovery keys, the root token, the `BACKUP_*` settings and the Cloudflare login
outside OpenBao: they are what restores it.

## Add a project

Needs the root token. The project gets a read-only AppRole for `kv/general/*` and `kv/tax/*`.

```bash
read -rs BAO_TOKEN && export BAO_TOKEN
./add-project.sh tax
unset BAO_TOKEN
```

To add all five current projects and sign in, in one go; it asks for the root token and then the
owner password, and is safe to run again:

```bash
./setup-projects.sh
```

## Sign in

Keeps a 50-day token in `~/.vault-token`, which the commands below use. Anyone who can read that
file can read and change every credential. If this Mac is lost, use the root token to revoke it:
`bao token revoke -mode=path auth/userpass/login/owner`.

```bash
./login.sh
```

On mini2, sign out as soon as the work is done. It cancels the token and removes the file:

```bash
./logout.sh
```

## Store a credential

From an env file, or typed with `-`. Other fields of the entry stay, each value is read back, and
none is shown.

```bash
./put-secret.sh general/resend ~/ws/tax/mini2/.env RESEND_API_KEY
./put-secret.sh general/telnyx ~/ws/tax/.env TELNYX_API_KEY=TELYNX_API_KEY   # FIELD=NAME_IN_FILE
./put-secret.sh general/gemini - GEMINI_API_KEY
```

## Start an app with its credentials

Commit a `.env.template` beside the app. A line is a plain value or a reference:

```
NEXT_PUBLIC_SERVER_URL=https://tax.sinokay.com
RESEND_API_KEY=bao:general/resend#RESEND_API_KEY
```

```bash
./with-env.sh ~/ws/tax/mini2 docker --context mini2 compose -f ~/ws/tax/mini2/compose.yaml up -d
```

The command gets the values in its environment and no `.env` is ever written. If an entry is
missing, the command does not start. Containers keep what they were started with, so they restart
without OpenBao; starting or deploying needs it running and `./login.sh` in the last 50 days.
Compose must name each variable as `${NAME:?}`, so that a deploy without `with-env.sh` stops.

Before deleting an old `.env`, compare it; only names are shown:

```bash
./check-env.sh ~/ws/tax/mini2
```

`others/openbao/.env` is the exception: OpenBao can't read its own seal key from itself.

## Replace a key

```bash
./put-secret.sh --replace general/resend - RESEND_API_KEY
./where-used.sh general/resend
```

Deploy every app it lists again, and copy the key to GitHub where a workflow uses it. Revoke
the old key only after that.

## Copy to GitHub Actions

GitHub's runners can't reach OpenBao, so their secrets are copies.

```bash
. ./lib.sh
BAO_TOKEN=$(cat ~/.vault-token) bao_run kv get -mount=kv -field=CLAUDE_CODE_OAUTH_TOKEN general/claude |
  gh secret set CLAUDE_CODE_OAUTH_TOKEN -R fanchuanster/tax
```

## Tests

They start a throwaway OpenBao in the current Docker context, and never use mini2.

```bash
python -m pytest -q
```

## Backup

The `backup` service saves a snapshot to the `openbao/` folder of kj's private R2 bucket
`recirc-backups` when it starts and every 24 hours, and reads each upload back to compare it. After
a good backup it removes snapshots older than 90 days from `openbao/history/`; `latest.snap` always
stays, so a stopped backup can't age out the last copy. The bucket's own 21-day rules cover only
kj's `db/`, `base/` and `wal/`: never add one for the whole bucket. With no backup for 25 hours the
container turns unhealthy. Snapshots are encrypted: they are useless without `SEAL_KEY`.

Set it up once, after the first run. `infra/openbao.tf` makes a token for
that bucket only (R2 can't limit one to a folder, so it also reaches kj's backups), and the vault
login it uses can only take snapshots.

```bash
../../infra/tf apply
read -rs BAO_TOKEN && export BAO_TOKEN
./setup-backup.sh
docker --context mini2 compose up -d --build
docker --context mini2 exec openbao-backup-1 backup.sh now
```

## Restore anywhere

Needs only Docker, this folder, `SEAL_KEY` from the password manager and a snapshot. Without any
working R2 key, download `latest.snap` from the Cloudflare dashboard (R2, `recirc-backups/openbao/`).

```bash
cp .env.template .env                     # then fill in SEAL_KEY only
docker compose up -d openbao
DOCKER_CONTEXT_NAME=$(docker context show) ./restore.sh latest.snap
```

It only restores into a new, empty vault. The original root token, recovery keys and project logins
work again. Changes made after the snapshot are lost, at most 24 hours. Keep the Cloudflare login
outside the vault, or the snapshot is out of reach when it is needed.

`docker compose down -v` here deletes the vault.
