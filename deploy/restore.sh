#!/usr/bin/env bash
# Restore an encrypted backup into a database (runs in the tools container).
#
#   restore.sh <file.dump.age | latest | remote:daily/FILE> <target-database> [--replace]
#
# The age PRIVATE key is read from /run/secrets/age.key (mount it read-only for this one run; it never lives on
# the VM otherwise). The sha256 beside the file is checked before decrypting. Without --replace the target must
# not exist (a scratch restore: safe while the site runs). With --replace the target is dropped and recreated:
# stop api, scheduler and monitors first (docs/internal/RUNBOOK.md, "Restore"). Afterwards run the migration runner.
set -euo pipefail
SRC="$1"; TARGET="$2"; MODE="${3:-}"
KEY=${AGE_KEY_FILE:-/run/secrets/age.key}
ROOT=${BACKUP_DIR:-/backups}
[ -r "$KEY" ] || { echo "[restore] age key not readable at $KEY" >&2; exit 2; }

if [ "$SRC" = latest ]; then
  SRC=$(ls -1 "$ROOT"/daily/ephemeris_*.dump.age | sort | tail -1)
elif [[ "$SRC" == *:* ]]; then
  : "${BACKUP_RCLONE_TARGET:?}"
  mkdir -p /tmp/restore && rclone copy "$BACKUP_RCLONE_TARGET/$(dirname "${SRC#*:}")" /tmp/restore \
    --include "$(basename "$SRC")*" && SRC="/tmp/restore/$(basename "$SRC")"
fi
[ -f "$SRC" ] || { echo "[restore] no such file: $SRC" >&2; exit 2; }
(cd "$(dirname "$SRC")" && sha256sum -c "$(basename "$SRC").sha256" >/dev/null) \
  && echo "[restore] sha256 OK: $(basename "$SRC")" || { echo "[restore] sha256 MISMATCH" >&2; exit 1; }

EXISTS=$(psql -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$TARGET'")
if [ -n "$EXISTS" ]; then
  [ "$MODE" = --replace ] || { echo "[restore] $TARGET exists; pass --replace (after stopping the app)" >&2; exit 2; }
  psql -d postgres -qc "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$TARGET'" >/dev/null
  psql -d postgres -qc "DROP DATABASE \"$TARGET\""
fi
psql -d postgres -qc "CREATE DATABASE \"$TARGET\""
t0=$(date +%s)
age -d -i "$KEY" "$SRC" | pg_restore -d "$TARGET" --no-owner --exit-on-error
echo "[restore] $(basename "$SRC") -> $TARGET in $(( $(date +%s) - t0 )) s"
psql -d "$TARGET" -At -c "SELECT 'entities=' || count(*) FROM entities" \
  -c "SELECT 'tle_history=' || count(*) FROM tle_history" -c "SELECT 'alerts=' || count(*) FROM alerts" \
  -c "SELECT 'users=' || count(*) FROM users" \
  -c "SELECT 'migrations=' || string_agg(version, ',' ORDER BY version) FROM schema_migrations"
