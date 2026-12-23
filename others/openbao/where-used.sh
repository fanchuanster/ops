#!/bin/sh
exec python3 "$(dirname "$0")/bao_env.py" where "$@"
