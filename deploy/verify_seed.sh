#!/usr/bin/env bash
# Restore a seed into a scratch database, migrate it and run every check (deploy/verify_seed.py).
#
#   deploy/verify_seed.sh deploy/seed/ephemeris_seed_X.dump [--container ephemeris1-db] [--keep]
#
# VERIFY_URL_BASE: how python reaches that Postgres, without the database name
#   (laptop default: the host/port/user/password of DATABASE_URL in backend/.env).
# The scratch database `ephemeris_seed_verify` is dropped at the end unless --keep is given.
set -euo pipefail
export MSYS_NO_PATHCONV=1
SEED="$1"; shift
CONTAINER=ephemeris1-db
KEEP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --container) CONTAINER="$2"; shift 2;;
    --keep) KEEP=1; shift;;
    *) echo "unknown option $1" >&2; exit 2;;
  esac
done
DB=ephemeris_seed_verify
PY=${PYTHON:-python}
[ -x venv/Scripts/python.exe ] && PY=venv/Scripts/python.exe

(sha256sum -c "$SEED.sha256" 2>/dev/null || (cd "$(dirname "$SEED")" && shasum -a 256 -c "$(basename "$SEED").sha256")) >/dev/null \
  && echo "PASS  seed sha256 matches" || { echo "FAIL  seed sha256"; exit 1; }

docker exec "$CONTAINER" psql -U ephemeris -d postgres -qc "DROP DATABASE IF EXISTS $DB" -c "CREATE DATABASE $DB"
t0=$(date +%s)
docker exec -i "$CONTAINER" pg_restore -U ephemeris -d "$DB" --no-owner --exit-on-error < "$SEED"
echo "[verify_seed] restored in $(( $(date +%s) - t0 )) s"

if [ -z "${VERIFY_URL_BASE:-}" ]; then
  VERIFY_URL_BASE=$(PYTHONIOENCODING=utf-8 "$PY" -c "
from urllib.parse import urlsplit
from backend.config import load_settings
u = urlsplit(load_settings().database_url); print(f'{u.scheme}://{u.netloc}')")
fi
rc=0
PYTHONIOENCODING=utf-8 ENABLE_BACKGROUND_JOBS=false "$PY" -m deploy.verify_seed \
  --database-url "$VERIFY_URL_BASE/$DB" --manifest "$SEED.manifest.json" || rc=$?
[ "$KEEP" = 1 ] || docker exec "$CONTAINER" psql -U ephemeris -d postgres -qc "DROP DATABASE IF EXISTS $DB"
exit $rc
