#!/bin/zsh
# Run the test suite: sets up .venv like run.sh on first use, adds pytest, then runs it.
#   tools/test.sh                 # everything
#   tools/test.sh -m "not e2e"    # skip the browser tests
cd "$(dirname "$0")/.."
# browser-use (which drives Chrome) needs Python 3.11+; the Mac's own python3 is 3.9
new_enough() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; }
if [ -x .venv/bin/python ] && ! new_enough .venv/bin/python; then
  echo ".venv is on Python $(.venv/bin/python -V 2>&1 | cut -d' ' -f2), older than the 3.11 browser-use needs." >&2
  echo "Move it aside (mv .venv .venv-old) and run this again to rebuild it." >&2
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  PY=""
  for p in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v $p >/dev/null && new_enough $p; then PY=$p; break; fi
  done
  [ -n "$PY" ] || { echo "Needs Python 3.11+ (brew install python@3.12 python-tk@3.12)" >&2; exit 1; }
  $PY -m venv .venv && .venv/bin/pip install -q --upgrade pip && \
  .venv/bin/pip install -q -r requirements.txt
fi
.venv/bin/python -c "import pytest" 2>/dev/null || .venv/bin/pip install -q -r requirements-dev.txt
exec .venv/bin/python -m pytest "$@"
