# OpenBao on mini2

Holds the credentials of every project. Runs through the `mini2` Docker context, at
`https://mini2.local:8200` on the home network only.

`.env` holds `SEAL_KEY`, which unseals the vault by itself after a reboot. **Keep a copy in a
password manager: without it neither the vault nor any snapshot can be opened.** The key also
sits in the container's settings on mini2, so whoever controls mini2's Docker can open the vault.

## Deploy

```bash
docker --context mini2 compose up -d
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
export BAO_ADDR=https://mini2.local:8200 BAO_CACERT=~/ws/ops/others/openbao/ca.pem
bao kv put kv/tax/resend api_key=-        # reads the value from stdin
bao kv get -field=api_key kv/tax/resend
```

## Backup

```bash
bao operator raft snapshot save openbao-$(date +%F).snap
```

Not scheduled yet. `docker compose down -v` here deletes the vault.
