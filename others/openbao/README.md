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

## Add a project

```bash
read -rs BAO_TOKEN && export BAO_TOKEN
./add-project.sh tax
```

The project gets a read-only AppRole that sees `kv/tax/*` and nothing else.

## Use it from this Mac

```bash
brew install openbao
export BAO_ADDR=https://mini2.taild10afa.ts.net:8200 BAO_CACERT=~/ws/ops/others/openbao/ca.pem
bao kv put kv/tax/resend api_key=-        # reads the value from stdin
bao kv get -field=api_key kv/tax/resend
```

## Backup

The `backup` service saves a snapshot to the private R2 bucket `openbao-backups` when it starts and
every 24 hours, and reads each upload back to compare it. `history/` keeps 90 days; `latest.snap`
never expires, so a stopped backup can't age out the last copy. With no backup for 25 hours the
container turns unhealthy. Snapshots are encrypted: they are useless without `SEAL_KEY`.

Set it up once, after the first run. `infra/openbao.tf` makes the bucket and a token that reaches
only that bucket, and the vault login it uses can only take snapshots.

```bash
../../infra/tf apply
read -rs BAO_TOKEN && export BAO_TOKEN
./setup-backup.sh
docker --context mini2 compose up -d --build
docker --context mini2 exec openbao-backup-1 backup.sh now
```

## Restore anywhere

Needs only Docker, this folder, `SEAL_KEY` from the password manager and a snapshot. Without any
working R2 key, download `latest.snap` from the Cloudflare dashboard (R2, `openbao-backups`).

```bash
cp .env.template .env                     # then fill in SEAL_KEY only
docker compose up -d openbao
DOCKER_CONTEXT_NAME=$(docker context show) ./restore.sh latest.snap
```

It only restores into a new, empty vault. The original root token, recovery keys and project logins
work again. Changes made after the snapshot are lost, at most 24 hours. Keep the Cloudflare login
outside the vault, or the snapshot is out of reach when it is needed.

`docker compose down -v` here deletes the vault.
