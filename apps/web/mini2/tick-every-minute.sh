#!/bin/sh
set -u

while true; do
  status=$(curl -sS -o /dev/null -w '%{http_code}' -X POST \
    -H "authorization: Bearer ${CONVERTER_SECRET}" \
    "${TICK_URL}") || status=unreachable
  if [ "$status" != 200 ]; then
    echo "$(date -u +%FT%TZ) tick: ${status}"
  fi
  sleep 60
done
