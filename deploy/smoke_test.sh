#!/usr/bin/env bash
# Run the rehearsal smoke test (deploy/smoke_test.py) against `deploy/rehearse.sh up`. One PASS/FAIL line per check.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}; [ -x venv/Scripts/python.exe ] && PY=venv/Scripts/python.exe
PYTHONIOENCODING=utf-8 exec "$PY" -m deploy.smoke_test "$@"
