bao_run() {
  docker --context "${DOCKER_CONTEXT_NAME:-mini2}" exec -i -e BAO_TOKEN "${BAO_CONTAINER:-openbao-openbao-1}" bao "$@"
}

need_terminal() {
  [ -t 0 ] || { echo "run it in a terminal: it asks for $1" >&2; exit 1; }
  trap 'stty echo' EXIT
  trap 'exit 130' INT TERM
}

ask_hidden() {
  printf '%s: ' "$1" >&2
  stty -echo
  IFS= read -r answer || true
  stty echo
  echo >&2
}

ask_root_token() {
  if [ -z "${BAO_TOKEN:-}" ]; then
    ask_hidden "Root token"
    BAO_TOKEN=$answer
  fi
  export BAO_TOKEN
  bao_run token lookup >/dev/null 2>&1 || { echo "OpenBao refused that token or can't be reached; nothing was changed" >&2; exit 1; }
}
