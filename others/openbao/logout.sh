#!/bin/sh
set -eu

cd "$(dirname "$0")"
. ./lib.sh

token_file=${BAO_TOKEN_FILE:-$HOME/.vault-token}
[ -f "$token_file" ] || { echo "not signed in"; exit 0; }

BAO_TOKEN=$(cat "$token_file")
export BAO_TOKEN
if ! answer=$(bao_run token revoke -self 2>&1); then
  case "$answer" in
    *"invalid token"*|*"permission denied"*) ;;
    *) echo "OpenBao can't be reached, so the token still works and was kept; try again" >&2; exit 1 ;;
  esac
fi
rm -f "$token_file"
echo "signed out"
