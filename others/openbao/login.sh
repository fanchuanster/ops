#!/bin/sh
set -eu

cd "$(dirname "$0")"
. ./lib.sh

owner=${1:-owner}
token_file=${BAO_TOKEN_FILE:-$HOME/.vault-token}
need_terminal "the password"
ask_hidden "Password for $owner"

token=$(printf %s "$answer" | BAO_TOKEN='' bao_run write -field=token "auth/userpass/login/$owner" password=- 2>/dev/null) ||
  { echo "sign-in failed: wrong password, or OpenBao can't be reached" >&2; exit 1; }

umask 077
next=$(mktemp "$token_file.XXXXXX")
printf %s "$token" > "$next"
mv "$next" "$token_file"
hours=$(BAO_TOKEN=$token bao_run token lookup -format=json |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["data"]["ttl"] // 3600 + 1)')
echo "signed in as $owner for $((hours / 24)) days and $((hours % 24)) hours"
