#!/bin/sh
set -eu

snapshot=${1:?usage: DOCKER_CONTEXT_NAME=<context> ./restore.sh <file.snap>}
context=${DOCKER_CONTEXT_NAME:?name the Docker context to restore into}
container=${BAO_CONTAINER:-openbao-openbao-1}

bao_run() {
  docker --context "$context" exec -i -e BAO_TOKEN "$container" bao "$@"
}

wait_for() {
  for _ in $(seq 60); do
    bao_run status -format=json 2>/dev/null | grep -q "$1" && return 0
    sleep 1
  done
  echo "timed out waiting for $1" >&2
  return 1
}

export BAO_TOKEN=
bao_run status -format=json 2>/dev/null | grep -q '"initialized": false' ||
  { echo "refusing: $container is not a new, empty vault" >&2; exit 1; }

BAO_TOKEN=$(bao_run operator init -format=json |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["root_token"])')
wait_for '"sealed": false'
for _ in $(seq 60); do
  bao_run token lookup >/dev/null 2>&1 && break
  sleep 1
done

docker --context "$context" exec -i "$container" sh -c 'cat > /tmp/restore.snap' < "$snapshot"
bao_run operator raft snapshot restore -force /tmp/restore.snap
docker --context "$context" exec "$container" rm -f /tmp/restore.snap
docker --context "$context" restart "$container" >/dev/null
wait_for '"sealed": false'
echo "restored: sign in with the root token or a login from the original vault"
