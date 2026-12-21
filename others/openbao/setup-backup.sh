#!/bin/sh
set -eu

cd "$(dirname "$0")"
: "${BAO_TOKEN:?}"
export BAO_TOKEN
umask 077

bao_run() {
  docker --context "${DOCKER_CONTEXT_NAME:-mini2}" exec -i -e BAO_TOKEN "${BAO_CONTAINER:-openbao-openbao-1}" bao "$@"
}

env_file=${ENV_FILE:-.env}
r2=$(${R2_ENV_COMMAND:-../../infra/tf output -json openbao_backup_env})

bao_run auth list -format=json | grep -q '"approle/"' || bao_run auth enable approle
bao_run policy write vault-backup - <<EOF
path "sys/storage/raft/snapshot" { capabilities = ["read"] }
EOF
bao_run write auth/approle/role/vault-backup token_policies=vault-backup token_ttl=10m token_max_ttl=10m
role_id=$(bao_run read -field=role_id auth/approle/role/vault-backup/role-id)
secret_id=$(bao_run write -f -field=secret_id auth/approle/role/vault-backup/secret-id)

next=$(mktemp "$env_file.XXXXXX")
trap 'rm -f "$next"' EXIT
grep -v '^BACKUP_' "$env_file" > "$next"
printf 'BACKUP_ROLE_ID=%s\nBACKUP_SECRET_ID=%s\n' "$role_id" "$secret_id" >> "$next"
printf %s "$r2" | python3 -c 'import json, sys
for name, value in json.load(sys.stdin).items():
    print(f"{name}={value}")' >> "$next"
mv "$next" "$env_file"
echo "backup settings written to $env_file"
