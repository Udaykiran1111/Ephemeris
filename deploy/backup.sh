#!/usr/bin/env bash
# Nightly backup (runs in the tools container: docker compose ... run --rm backup).
#   pg_dump -Fc of the database -> encrypted with age to BACKUP_AGE_RECIPIENT -> /backups/daily/
#   Sundays (UTC) also -> /backups/weekly/.  Keeps BACKUP_KEEP_DAILY (7) daily and BACKUP_KEEP_WEEKLY (4) weekly,
#   locally and, when BACKUP_RCLONE_TARGET is set, on the object-storage target (rclone copy, same retention).
# Env: PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE (compose sets them), BACKUP_AGE_RECIPIENT (required),
#      BACKUP_RCLONE_TARGET (optional, e.g. oci:ephemeris-backups), ALERT_WEBHOOK_URL (optional, failure notice).
# Each file has a .sha256 of the ENCRYPTED bytes and a .json manifest (row counts) beside it.
# No plaintext dump ever touches the disk: pg_dump streams straight into age.
set -euo pipefail
umask 077
: "${BACKUP_AGE_RECIPIENT:?set BACKUP_AGE_RECIPIENT (age public key) in deploy/.env.production}"
KEEP_D=${BACKUP_KEEP_DAILY:-7}
KEEP_W=${BACKUP_KEEP_WEEKLY:-4}
ROOT=${BACKUP_DIR:-/backups}
TS=$(date -u +%Y%m%dT%H%MZ)
NAME="ephemeris_${TS}.dump.age"
mkdir -p "$ROOT/daily" "$ROOT/weekly"

fail() {
  echo "[backup] FAILED: $*" >&2
  if [ -n "${ALERT_WEBHOOK_URL:-}" ]; then
    curl -fsS -m 10 -d "Ephemeris backup FAILED on $(hostname) at $TS: $*" "$ALERT_WEBHOOK_URL" >/dev/null 2>&1 || true
  fi
  exit 1
}
trap 'fail "line $LINENO"' ERR

t0=$(date +%s)
pg_dump -Fc -Z 6 --no-owner --no-privileges | age -r "$BACKUP_AGE_RECIPIENT" > "$ROOT/daily/$NAME.part"
mv "$ROOT/daily/$NAME.part" "$ROOT/daily/$NAME"
sha256sum "$ROOT/daily/$NAME" | sed "s#  .*/#  #" > "$ROOT/daily/$NAME.sha256"
psql -At -c "SELECT json_build_object('file', '$NAME', 'utc', '$TS',
  'entities', (SELECT count(*) FROM entities), 'tle_history', (SELECT count(*) FROM tle_history),
  'alerts', (SELECT count(*) FROM alerts), 'users', (SELECT count(*) FROM users),
  'ingestion_runs', (SELECT count(*) FROM ingestion_runs),
  'schema_migrations', (SELECT string_agg(version, ',' ORDER BY version) FROM schema_migrations))" \
  > "$ROOT/daily/$NAME.json"
SIZE=$(du -h "$ROOT/daily/$NAME" | cut -f1)
echo "[backup] $NAME ($SIZE) in $(( $(date +%s) - t0 )) s"

if [ "$(date -u +%u)" = 7 ]; then
  cp "$ROOT/daily/$NAME"* "$ROOT/weekly/"
  echo "[backup] weekly copy kept"
fi

prune_local() {   # dir keep
  ls -1 "$1"/ephemeris_*.dump.age 2>/dev/null | sort -r | tail -n +"$(( $2 + 1 ))" | while read -r f; do
    rm -f "$f" "$f.sha256" "$f.json"; echo "[backup] pruned $(basename "$f")"; done
}
prune_local "$ROOT/daily" "$KEEP_D"
prune_local "$ROOT/weekly" "$KEEP_W"

if [ -n "${BACKUP_RCLONE_TARGET:-}" ]; then
  for kind in daily weekly; do
    rclone copy --include "ephemeris_*" "$ROOT/$kind" "$BACKUP_RCLONE_TARGET/$kind"
    keep=$([ $kind = daily ] && echo "$KEEP_D" || echo "$KEEP_W")
    rclone lsf --include "ephemeris_*.dump.age" "$BACKUP_RCLONE_TARGET/$kind" | sort -r | tail -n +"$(( keep + 1 ))" \
      | while read -r f; do
          for x in "$f" "$f.sha256" "$f.json"; do rclone deletefile "$BACKUP_RCLONE_TARGET/$kind/$x" 2>/dev/null || true; done
          echo "[backup] pruned remote $kind/$f"
        done
  done
  echo "[backup] uploaded to $BACKUP_RCLONE_TARGET"
fi
echo "[backup] done"
