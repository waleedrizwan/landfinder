#!/bin/zsh
# One-command runner: sets up the Python environment on first run, then scrapes.
cd "$(dirname "$0")"
. tools/venv.sh
exec .venv/bin/python -W ignore -m landfinder "$@"
