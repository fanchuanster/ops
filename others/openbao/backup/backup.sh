#!/bin/sh
set -eu

log() {
  echo "$(date -u '+%FT%TZ') backup: $*"
}

configured() {
  [ -n "$BACKUP_ROLE_ID" ] && [ -n "$BACKUP_SECRET_ID" ] &&
    [ -n "$RCLONE_CONFIG_R2_ENDPOINT" ] && [ -n "$RCLONE_CONFIG_R2_ACCESS_KEY_ID" ] &&
    [ -n "$RCLONE_CONFIG_R2_SECRET_ACCESS_KEY" ]
}

upload() {
  file=$1
  dest=$2
  rclone copyto "$file" "$dest" || return 1
  [ "$(rclone cat "$dest" | sha256sum)" = "$(sha256sum < "$file")" ]
}

snapshot() {
  BAO_TOKEN=$(printf %s "$BACKUP_SECRET_ID" |
    bao write -field=token auth/approle/login role_id="$BACKUP_ROLE_ID" secret_id=-) || return 1
  export BAO_TOKEN
  work=$(mktemp -d)
  file="$work/openbao.snap"
  key="$BACKUP_DEST/history/$(date -u +%Y-%m-%dT%H%M%SZ).snap"
  if bao operator raft snapshot save "$file" && upload "$file" "$key" && upload "$file" "$BACKUP_DEST/latest.snap"; then
    log "$key $(wc -c < "$file") bytes, read back and matched"
    touch /tmp/last-success
    rclone delete --min-age 90d "$BACKUP_DEST/history" || log "could not remove snapshots older than 90 days"
    rm -rf "$work"
    return 0
  fi
  rm -rf "$work"
  return 1
}

case "${1:-}" in
  now)
    configured || { log "not configured: run ./setup-backup.sh"; exit 1; }
    snapshot
    exit $?
    ;;
  healthy)
    [ -n "$(find /tmp/last-success -mmin -1500 2>/dev/null)" ]
    exit $?
    ;;
esac

configured || log "not configured: run ./setup-backup.sh"
while :; do
  if configured && snapshot; then
    sleep 86400
  else
    log "no backup made, trying again in 5 minutes"
    sleep 300
  fi
done
