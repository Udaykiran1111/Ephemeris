# Monitoring (production VM)

All free. Nothing here sends data about users; the checks only read two public endpoints.

## What exists on the server

| Check | Where | What it says |
|---|---|---|
| `GET https://$DOMAIN/api/health` | API (also the container healthcheck) | `200 {"status":"ok","db":"ok"}`, or `503` when the database does not answer within 2 s |
| `GET https://$DOMAIN/api/health/status` | API | one line, e.g. `ephemeris OK \| db ok \| ingestion OK, last success 2026-12-06 05:05Z \| scheduler on \| monitors off`. The word after `ephemeris` is `OK`, `WARN` (ingestion degraded/stale, scheduler halted) or `FAIL` (database down, or stale while the scheduler is on; HTTP 503) |
| `deploy/status.sh` | VM shell | containers, the status line, disk, last backup, certificate expiry |
| `deploy/disk_alert.sh` | hourly systemd timer | warns when `/` or Docker's directory passes `DISK_ALERT_PERCENT` (80) or the newest backup is older than 30 h |
| backup failures | `deploy/backup.sh` | non-zero exit in `journalctl -u ephemeris-backup`, plus a webhook message |
| logs | Docker json-file 10 MB × 5 per container (compose + `/etc/docker/daemon.json`); journald capped at 500 MB / 1 month | `dc logs --tail 100 api`, `journalctl -u ephemeris-backup` |

## External uptime check (free): UptimeRobot

An outside check notices what the VM cannot report itself (VM stopped or reclaimed, network down, certificate
expired). UptimeRobot's free plan: 50 monitors, 5-minute interval, e-mail alerts.

1. Sign up at uptimerobot.com (any e-mail you read).
2. **Add New Monitor** → type **HTTP(s)**, friendly name `Ephemeris health`, URL
   `https://YOUR_DOMAIN/api/health`, interval 5 minutes → Create. It alerts on anything but 2xx, including a 503.
3. **Add New Monitor** → type **Keyword**, name `Ephemeris ingestion`, URL `https://YOUR_DOMAIN/api/health/status`,
   keyword `ephemeris OK`, alert when keyword **not exists**, interval 5 minutes (or 30: ingestion moves slowly).
   This one turns red on WARN too (stale ingestion, scheduler halted): look at `deploy/status.sh` and
   [RUNBOOK.md](RUNBOOK.md) "Clear a scheduler halt".
4. **My Settings → Alert Contacts**: confirm the e-mail. Optional: the free mobile app for push alerts.
5. Optional, also free: an SSL-expiry alert is included in the HTTP(s) monitor settings ("SSL errors / expiry").

Any equivalent works (Better Stack free tier, Freshping, a cron job on another machine running
`curl -fsS https://YOUR_DOMAIN/api/health`).

## Push alerts from the VM (optional): ntfy

`ALERT_WEBHOOK_URL` receives the disk/backup warnings as a plain-text POST. Free with ntfy.sh:

1. Pick a long, unguessable topic name, e.g. `ephemeris-` followed by 16 random characters
   (`openssl rand -hex 8`). Anyone who knows the topic can read it: put nothing secret in it (the messages contain
   only host name, disk percentage and backup file name).
2. Install the ntfy app on your phone and subscribe to that topic.
3. In `deploy/.env.production`: `ALERT_WEBHOOK_URL=https://ntfy.sh/<your topic>`.
4. Test: `curl -d "test from the VM" https://ntfy.sh/<your topic>`.

## What to do on an alert

| Alert | First look | Then |
|---|---|---|
| health down | `deploy/status.sh`; `dc ps`; `dc logs --tail 100 api db` | RUNBOOK "Update / rollback"; if the VM is gone, "VM reclaimed" |
| `ephemeris WARN`, ingestion stale | `dc logs --tail 50 scheduler`; `dc exec api python -m pipeline.scheduler --status` | halted → RUNBOOK "Clear a scheduler halt" |
| disk > 80 % | `docker system df`; `du -sh deploy/backups` | `docker image prune -f` (old image layers); lower `BACKUP_KEEP_DAILY` |
| backup older than 30 h | `journalctl -u ephemeris-backup -n 50` | fix and run `sudo systemctl start ephemeris-backup` |
