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

Owner commands (NOT run yet):
```
:: 1) apply migration 008 (DB flag table, created disabled)
docker exec -i ephemeris1-db psql -U ephemeris -d ephemeris -v ON_ERROR_STOP=1 < db\migrations\008_ingestion_scheduler.sql
:: 2) register the task (every 30 min, as the logged-on user)
schtasks /Create /TN "Ephemeris\IngestionTick" /SC MINUTE /MO 30 /TR "\"D:\Downloads\ephemeris1\tools\scheduler\run_tick.cmd\"" /F
:: 3) turn both switches on
setx EPHEMERIS_SCHEDULER_ENABLED true
docker exec ephemeris1-db psql -U ephemeris -d ephemeris -c "UPDATE ingestion_scheduler SET enabled = true, updated_at = now(), updated_by = 'owner' WHERE id = 1;"
```
To stop: `UPDATE ingestion_scheduler SET enabled = false …` (immediate) or `setx EPHEMERIS_SCHEDULER_ENABLED false`,
or disable the task. To clear a halt: `UPDATE ingestion_scheduler SET halted_at = NULL, halted_reason = NULL …`.

**In-process (not recommended).** A loop inside the API would only run while the API runs, and the existing
switch for background loops (`ENABLE_BACKGROUND_JOBS`) also starts the anomaly/conjunction loops, which
write alerts. Keeping the scheduler out of the API avoids both.

## Timing note
The `active` status turns STALE 24 h after its last successful run (2026-11-24 06:36 UTC → about
2026-11-25 06:36 UTC = 12:06 IST). With the scheduler on, the first tick fetches `active` immediately (last
attempt > 3 h ago).
