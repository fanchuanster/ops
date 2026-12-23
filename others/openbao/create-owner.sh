#!/bin/sh
set -eu

cd "$(dirname "$0")"
. ./lib.sh

owner=${1:-owner}
sign_in_time=1200h
case "$owner" in *[!a-z0-9-]*) echo "the login name must be a-z, 0-9 or -" >&2; exit 1 ;; esac

need_terminal "the root token and a password"

ask_root_token

ask_hidden "New password for $owner"
password=$answer
[ "${#password}" -ge 12 ] || { echo "use at least 12 characters; nothing was changed" >&2; exit 1; }
ask_hidden "Same password again"
[ "$password" = "$answer" ] || { echo "the passwords differ; nothing was changed" >&2; exit 1; }

auth_methods=$(bao_run auth list -format=json)
secret_engines=$(bao_run secrets list -format=json)
echo "$auth_methods" | grep -q '"userpass/"' || bao_run auth enable userpass
echo "$secret_engines" | grep -q '"kv/"' || bao_run secrets enable -path=kv -version=2 kv

bao_run auth tune -max-lease-ttl="$sign_in_time" userpass/

bao_run policy write owner - <<EOF
path "kv/*" { capabilities = ["create", "read", "update", "patch", "delete", "list"] }
EOF
printf %s "$password" | bao_run write "auth/userpass/users/$owner" password=- \
  token_policies=owner token_ttl=$sign_in_time token_max_ttl=$sign_in_time >/dev/null

printf %s "$password" | BAO_TOKEN='' bao_run write -field=token "auth/userpass/login/$owner" password=- >/dev/null ||
  { echo "$owner was saved but could not sign in" >&2; exit 1; }
echo "$owner can sign in and manage every credential under kv/"
