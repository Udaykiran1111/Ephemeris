# Controlled ingestion scheduler

Status: **built, OFF**. Not registered with Windows Task Scheduler; env switch not set; DB flag false.
Migration 008 is verified on scratch; the live apply is pending (refused by the session's permission
classifier — owner to run it). Without 008 the scheduler reports "disabled (migration 008 not applied)".

## What it does (`pipeline/scheduler.py`)
| job | how often | request |
|---|---|---|
| `active` | every 3 h, never sooner than 2 h after the last attempt | `gp.php?GROUP=active&FORMAT=json` |
| `fengyun-1c-debris`, `cosmos-2251-debris`, `iridium-33-debris`, `planet` | once per 24 h each | one `gp.php` request each |
| `satcat` (decay dates only) | once per 24 h | `pub/satcat.csv` |

- One tick = at most ONE job = ONE HTTP request; `active` first, then the most overdue daily job.
- Staged pipeline only (`pipeline.run.run_group`, `pipeline.celestrak_satcat.run_satcat`); every stage is
  recorded in `ingestion_runs`. Honest User-Agent `Ephemeris/0.3 (orbital-awareness research prototype;
  python-httpx)`. No retry loop. Legacy loaders never used. Alerts never read or written (tested).
- Stop rules: HTTP 429 or a non-"not updated" 403 → tick stops, recorded, and the scheduler is **halted**
  (`ingestion_scheduler.halted_at/halted_reason`) until the owner clears it. 5xx → tick stops, recorded,
  not halted (next due time applies). CelesTrak's "has not updated" 403 is `not_modified` (normal).
- Kill switch: runs only when `EPHEMERIS_SCHEDULER_ENABLED=true` (environment or `backend/.env`) AND
  `ingestion_scheduler.enabled = true` AND not halted. Both default off.
- Visible state: `GET /ingestion/scheduler`; footer shows "Scheduler off (kill switch)" / "on · next active
  HH:MM UTC" / "halted".

## How it starts on a Windows laptop — recommendation: Task Scheduler
**Windows Task Scheduler (recommended).** A task runs `tools\scheduler\run_tick.cmd` every 30 minutes; each
run is one short process doing at most one request, then exits. Independent of the API process; survives
API restarts; nothing runs when the laptop is off or asleep (the next tick after wake catches up, still one
request per tick). Needs Docker Desktop (the DB) running; if the DB is unreachable the tick exits with an
error and records nothing. Log: `logs\scheduler_ticks.log`.

Owner commands (NOT run yet). Run from the repo root in this session with the `!` prefix (Git Bash:
`MSYS_NO_PATHCONV=1` stops `/Create`-style arguments being rewritten as paths). The env switch goes in
`backend/.env`, which every tick loads itself; `setx` would only reach Task Scheduler after a fresh sign-in.
```
# 1) apply 008 and verify (created disabled)
docker exec -i ephemeris1-db psql -U ephemeris -d ephemeris -v ON_ERROR_STOP=1 < db/migrations/008_ingestion_scheduler.sql
docker exec ephemeris1-db psql -U ephemeris -d ephemeris -c "select version from schema_migrations order by version;" -c "select id, enabled, halted_at, updated_by from ingestion_scheduler;"
venv/Scripts/python.exe -m pipeline.scheduler --status
# 2) register and confirm the task (every 30 min; ticks do nothing while the switches are off)
MSYS_NO_PATHCONV=1 schtasks /Create /TN "Ephemeris\IngestionTick" /SC MINUTE /MO 30 /TR "D:\Downloads\ephemeris1\tools\scheduler\run_tick.cmd" /F
MSYS_NO_PATHCONV=1 schtasks /Query /TN "Ephemeris\IngestionTick" /V /FO LIST
# 3) turn both switches on
printf '\nEPHEMERIS_SCHEDULER_ENABLED=true\n' >> backend/.env
docker exec ephemeris1-db psql -U ephemeris -d ephemeris -c "UPDATE ingestion_scheduler SET enabled = true, updated_at = now(), updated_by = 'owner' WHERE id = 1;"
venv/Scripts/python.exe -m pipeline.scheduler --status
# off again: DB flag (immediate), env line, task
docker exec ephemeris1-db psql -U ephemeris -d ephemeris -c "UPDATE ingestion_scheduler SET enabled = false, updated_at = now(), updated_by = 'owner' WHERE id = 1;"
sed -i 's/^EPHEMERIS_SCHEDULER_ENABLED=true/EPHEMERIS_SCHEDULER_ENABLED=false/' backend/.env
MSYS_NO_PATHCONV=1 schtasks /Change /TN "Ephemeris\IngestionTick" /DISABLE
```
To clear a halt: `UPDATE ingestion_scheduler SET halted_at = NULL, halted_reason = NULL, updated_by = 'owner' WHERE id = 1;`

## Interrupted runs (added 2026-11-24 after the 22:32 IST tick was killed)
The first live tick fetched and validated `active`, then the process was terminated during the
database write (Task Scheduler result 0xC000013A: console closed / Ctrl+C / logoff). The write is one
transaction, so nothing was stored (0 element sets, 0 entities touched, 0 duplicates); only its
`normalize` ledger row (id 24) was left `running`.
- **Recovery:** a stage still `running` 30 min after it started is marked `failed` by a guarded update
  (re-checks `status = 'running'` and the cut-off; lists the exact rows). Runs at the start of an
  enabled tick, or by hand: `python -m pipeline.scheduler --recover-stuck` (dry run) and
  `--recover-stuck --apply`. Paused scheduler = no recovery and no requests.
- **Never a success:** the ingestion status reads only successful normalize stages.
- **Retry:** an attempt that did not complete (no successful normalize, not "not updated") is retried
  after the 2-h minimum gap, never the 3-h / 24-h job interval.
- **No window:** the task is re-registered as non-interactive (S4U, "run whether user is logged on or
  not", no stored password) by `tools\scheduler\install_task.ps1`: no console to close, survives
  logoff, runs on battery, starts missed runs, never overlaps, 20-min time limit.
  `run_tick.cmd` now runs Python unbuffered (`-u`) and logs start/end lines.

Re-register the task (non-elevated first; if it reports access denied, use the elevated form, which
opens a UAC prompt and a window that stays open with the result):
```
powershell -NoProfile -ExecutionPolicy Bypass -File tools/scheduler/install_task.ps1
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoExit -NoProfile -ExecutionPolicy Bypass -File D:\Downloads\ephemeris1\tools\scheduler\install_task.ps1'"
MSYS_NO_PATHCONV=1 schtasks /Query /TN "Ephemeris\IngestionTick" /V /FO LIST
```

**In-process (not recommended).** A loop inside the API would only run while the API runs, and the existing
switch for background loops (`ENABLE_BACKGROUND_JOBS`) also starts the anomaly/conjunction loops, which
write alerts. Keeping the scheduler out of the API avoids both.

## Timing note
The `active` status turns STALE 24 h after its last successful run (2026-11-24 06:36 UTC → about
2026-11-25 06:36 UTC = 12:06 IST). With the scheduler on, the first tick fetches `active` immediately (last
attempt > 3 h ago).
