#!/usr/bin/env bash
# Restore drill: prove the newest backup restores, and time it, WITHOUT touching the running site.
#
#   deploy/restore_drill.sh --key /path/age-key.txt [--backup-dir deploy/backups] [--file NAME.dump.age]
#
# Starts a throwaway Postgres container (the production db image) on its own network, restores the backup into it
# with the tools image (sha256 check, age decrypt, pg_restore), runs the migration runner's status, compares row
# counts with the backup's .json manifest, prints the timings, then removes the container and network.
# Run monthly and after any change to backup.sh / restore.sh (docs/internal/RUNBOOK.md). Needs only Docker.
set -euo pipefail
export MSYS_NO_PATHCONV=1
KEY=""; DIR=deploy/backups; FILE=latest
DB_IMAGE=${DB_IMAGE:-ephemeris-db:16}; TOOLS_IMAGE=${TOOLS_IMAGE:-ephemeris-tools:local}
while [ $# -gt 0 ]; do
  case "$1" in
    --key) KEY="$2"; shift 2;;
    --backup-dir) DIR="$2"; shift 2;;
    --file) FILE="$2"; shift 2;;
    *) echo "unknown option $1" >&2; exit 2;;
  esac
done
[ -r "$KEY" ] || { echo "give --key (age private key file)" >&2; exit 2; }
abs() { (cd "$(dirname "$1")" && printf '%s/%s' "$(pwd -W 2>/dev/null || pwd)" "$(basename "$1")"); }
KEY_ABS=$(abs "$KEY"); DIR_ABS=$(cd "$DIR" && (pwd -W 2>/dev/null || pwd))
NET=ephemeris-drill-net; CT=ephemeris-drill-db
PW=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
OUT=$(mktemp)
cleanup() { rm -f "$OUT"; docker rm -f "$CT" >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup

T0=$(date +%s)
docker network create "$NET" >/dev/null
docker run -d --name "$CT" --network "$NET" --shm-size 256m -e POSTGRES_USER=ephemeris -e POSTGRES_DB=postgres \
  -e POSTGRES_PASSWORD="$PW" "$DB_IMAGE" >/dev/null
until docker exec "$CT" pg_isready -U ephemeris -q 2>/dev/null; do sleep 1; done
T1=$(date +%s)
echo "[drill] throwaway database up in $(( T1 - T0 )) s ($DB_IMAGE)"

docker run --rm --network "$NET" -e PGHOST="$CT" -e PGUSER=ephemeris -e PGPASSWORD="$PW" \
  -v "$DIR_ABS:/backups:ro" -v "$KEY_ABS:/run/secrets/age.key:ro" --entrypoint /usr/local/bin/restore.sh \
  "$TOOLS_IMAGE" "$FILE" ephemeris | tee "$OUT"
T2=$(date +%s)

NAME=$(grep -o 'ephemeris_[0-9TZ]*\.dump\.age' "$OUT" | head -1)
MAN="$DIR/daily/$NAME.json"; [ -f "$MAN" ] || MAN="$DIR/weekly/$NAME.json"
ok=1
for k in entities tle_history alerts users; do
  want=$(grep -o "\"$k\" *: *[0-9]*" "$MAN" | grep -o '[0-9]*$')
  got=$(grep -o "^$k=[0-9]*" "$OUT" | cut -d= -f2)
  if [ "$want" = "$got" ]; then echo "PASS  $k $got = manifest"; else echo "FAIL  $k $got != manifest $want"; ok=0; fi
done
echo "[drill] restore (verify + decrypt + pg_restore) $(( T2 - T1 )) s; total $(( T2 - T0 )) s"
rm -f "$OUT"
[ $ok = 1 ] && echo "[drill] PASS" || { echo "[drill] FAIL"; exit 1; }
