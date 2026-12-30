#!/bin/sh
if [ ! -x /Library/Developer/CommandLineTools/usr/bin/git ]; then
  echo "command line tools are missing  ->  xcode-select --install" >&2
  exit 1
fi
exec python3 "$(dirname "$(realpath "$0")")/machine.py" "$@"
