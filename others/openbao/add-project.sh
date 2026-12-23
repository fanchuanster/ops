#!/bin/sh
set -eu

cd "$(dirname "$0")"
. ./lib.sh

project=${1:?usage: BAO_TOKEN=... ./add-project.sh <project>}
case "$project" in *[!a-z0-9-]*) echo "project must be a-z, 0-9 or -" >&2; exit 1 ;; esac
case "$project" in default|general|owner|root|vault-backup) echo "$project is already used by OpenBao itself" >&2; exit 1 ;; esac
: "${BAO_TOKEN:?}"
export BAO_TOKEN

bao_run secrets list -format=json | grep -q '"kv/"' || bao_run secrets enable -path=kv -version=2 kv
bao_run auth list -format=json | grep -q '"approle/"' || bao_run auth enable approle

bao_run policy write "$project" - <<EOF
path "kv/data/general/*" { capabilities = ["read"] }
path "kv/metadata/general/*" { capabilities = ["read", "list"] }
path "kv/data/$project/*" { capabilities = ["read"] }
path "kv/metadata/$project/*" { capabilities = ["read", "list"] }
EOF

bao_run write "auth/approle/role/$project" token_policies="$project" token_ttl=1h token_max_ttl=24h
echo "$project can read kv/general/* and kv/$project/*"
