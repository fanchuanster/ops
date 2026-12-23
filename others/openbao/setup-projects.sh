#!/bin/sh
set -eu

cd "$(dirname "$0")"
. ./lib.sh

need_terminal "the root token and the owner password"
ask_root_token
for project in noblesee kj tax agent-vault uberx; do
  ./add-project.sh "$project"
done
unset BAO_TOKEN
./login.sh
