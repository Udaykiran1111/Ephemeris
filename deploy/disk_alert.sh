#!/usr/bin/env bash
# Disk-space alert (host side; hourly by deploy/systemd/ephemeris-disk-alert.timer).
# Warns when / or Docker's data directory is fuller than DISK_ALERT_PERCENT (default 80), and when the newest local
# backup is older than 30 h. Message goes to the journal and, if ALERT_WEBHOOK_URL is set (e.g. an ntfy.sh topic),
# to that URL. Reads DISK_ALERT_PERCENT / ALERT_WEBHOOK_URL from deploy/.env.production. Exit 1 when it warned.
set -uo pipefail
cd "$(dirname "$0")/.."
get() { grep -E "^$1=" deploy/.env.production 2>/dev/null | tail -1 | cut -d= -f2-; }
LIMIT=${DISK_ALERT_PERCENT:-$(get DISK_ALERT_PERCENT)}; LIMIT=${LIMIT:-80}
HOOK=${ALERT_WEBHOOK_URL:-$(get ALERT_WEBHOOK_URL)}
msgs=()
for mnt in / "$(docker info -f '{{.DockerRootDir}}' 2>/dev/null || echo /var/lib/docker)"; do
  [ -d "$mnt" ] || continue
  use=$(df --output=pcent "$mnt" | tail -1 | tr -dc 0-9)
  [ "${use:-0}" -ge "$LIMIT" ] && msgs+=("disk $mnt at ${use}% (limit ${LIMIT}%)")
done
newest=$(ls -1t deploy/backups/daily/ephemeris_*.dump.age 2>/dev/null | head -1)
if [ -z "$newest" ]; then
  msgs+=("no local backup in deploy/backups/daily")
elif [ $(( $(date +%s) - $(stat -c %Y "$newest") )) -gt 108000 ]; then
  msgs+=("newest backup $(basename "$newest") is older than 30 h")
fi
if [ ${#msgs[@]} -eq 0 ]; then echo "[disk_alert] ok"; exit 0; fi
text="Ephemeris on $(hostname): ${msgs[*]}"
echo "[disk_alert] WARN $text"
[ -n "$HOOK" ] && curl -fsS -m 10 -d "$text" "$HOOK" >/dev/null 2>&1
exit 1
