#!/usr/bin/env bash
# Build the clean public seed (custom-format pg_dump) from the live database or from a dump file.
#
#   deploy/make_seed.sh --from-db ephemeris                 # read-only pg_dump of that database
#   deploy/make_seed.sh --from-dump /path/ephemeris_x.sql   # plain SQL dump (pg_dump default) or .dump (-Fc)
#   options: --container NAME (postgres container to work in; default ephemeris1-db, the laptop's)
#            --out DIR        (default deploy/seed; git- and docker-ignored)
#
# How: the source is restored into a TEMPORARY database `ephemeris_seed_build_<time>` in the same Postgres
# container, deploy/seed_filter.sql removes everything that must not leave the owner's machine (Space-Track-derived
# rows, users incl. the demo `alice`, cases, audit log, plan work, synthetic alerts, subscriptions, legacy tables),
# then that database is dumped and dropped. The source database is only read (pg_dump); no live row changes.
# Output: ephemeris_seed_<UTC>.dump + .sha256 + .manifest.json (row counts that deploy/verify_seed.sh checks).
set -euo pipefail
export MSYS_NO_PATHCONV=1           # Git Bash on Windows: keep container paths as they are

CONTAINER=ephemeris1-db
OUT=deploy/seed
SRC_DB=""
SRC_DUMP=""
while [ $# -gt 0 ]; do
  case "$1" in
    --from-db) SRC_DB="$2"; shift 2;;
    --from-dump) SRC_DUMP="$2"; shift 2;;
    --container) CONTAINER="$2"; shift 2;;
    --out) OUT="$2"; shift 2;;
    *) echo "unknown option $1" >&2; exit 2;;
  esac
done
[ -n "$SRC_DB$SRC_DUMP" ] || { echo "give --from-db NAME or --from-dump FILE" >&2; exit 2; }

TS=$(date -u +%Y%m%dT%H%MZ)
BUILD="ephemeris_seed_build_$(date -u +%H%M%S)"
PSQL="docker exec -i $CONTAINER psql -U ephemeris -v ON_ERROR_STOP=1 -q"
mkdir -p "$OUT"
cleanup() { docker exec "$CONTAINER" psql -U ephemeris -d postgres -qc "DROP DATABASE IF EXISTS $BUILD" >/dev/null 2>&1 || true; }
trap cleanup EXIT

echo "[seed] build database $BUILD in $CONTAINER"
$PSQL -d postgres -c "CREATE DATABASE $BUILD"
t0=$(date +%s)
if [ -n "$SRC_DB" ]; then
  echo "[seed] copying $SRC_DB (pg_dump is read-only on the source)"
  docker exec "$CONTAINER" sh -c "pg_dump -U ephemeris -d '$SRC_DB' -Fc | pg_restore -U ephemeris -d $BUILD --no-owner --exit-on-error"
elif [[ "$SRC_DUMP" == *.sql ]]; then
  echo "[seed] restoring plain dump $SRC_DUMP"
  $PSQL -d "$BUILD" < "$SRC_DUMP" > /dev/null
else
  echo "[seed] restoring custom dump $SRC_DUMP"
  docker exec -i "$CONTAINER" pg_restore -U ephemeris -d "$BUILD" --no-owner --exit-on-error < "$SRC_DUMP"
fi
echo "[seed] source loaded in $(( $(date +%s) - t0 )) s; filtering"
$PSQL -d "$BUILD" < deploy/seed_filter.sql

COUNTS=$(docker exec "$CONTAINER" psql -U ephemeris -d "$BUILD" -At -c "
  SELECT json_build_object(
    'entities', (SELECT count(*) FROM entities),
    'tle_history', (SELECT count(*) FROM tle_history),
    'satcat_staging', (SELECT count(*) FROM satcat_staging),
    'element_set_quarantine', (SELECT count(*) FROM element_set_quarantine),
    'ingestion_runs', (SELECT count(*) FROM ingestion_runs),
    'alerts', (SELECT count(*) FROM alerts),
    'launches', (SELECT count(*) FROM launches),
    'schema_migrations', (SELECT string_agg(version, ',' ORDER BY version) FROM schema_migrations))")
FILE="$OUT/ephemeris_seed_$TS.dump"
docker exec "$CONTAINER" pg_dump -U ephemeris -d "$BUILD" -Fc -Z 6 --no-owner --no-privileges > "$FILE"
SHA=$( (sha256sum "$FILE" 2>/dev/null || shasum -a 256 "$FILE") | cut -d' ' -f1)
echo "$SHA  $(basename "$FILE")" > "$FILE.sha256"
printf '{"file": "%s", "built_utc": "%s", "source": "%s", "sha256": "%s", "counts": %s}\n' \
  "$(basename "$FILE")" "$TS" "${SRC_DB:-$(basename "$SRC_DUMP")}" "$SHA" "$COUNTS" > "$FILE.manifest.json"
echo "[seed] $FILE ($(du -h "$FILE" | cut -f1)) in $(( $(date +%s) - t0 )) s"
echo "[seed] counts: $COUNTS"
