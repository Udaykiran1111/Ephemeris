#!/usr/bin/env bash
# Smoke test (deploy/smoke_test.py), one PASS/FAIL line per check. No arguments: the laptop rehearsal
# (`deploy/rehearse.sh up`). `--base-url URL [--allow-writes --user NAME]`: any deployment over HTTP (see --help).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}; [ -x venv/Scripts/python.exe ] && PY=venv/Scripts/python.exe
PYTHONIOENCODING=utf-8 exec "$PY" -m deploy.smoke_test "$@"
