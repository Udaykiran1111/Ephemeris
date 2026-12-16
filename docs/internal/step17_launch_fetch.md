# Step 17: CelesTrak per-launch fetch (first tick)

Owner GO 2026-11-27. Branch `remediation/audit-2026-11`. Plan: `docs/internal/step16_report.md` § 3, changed by the owner's rules below.
Result: **one live request** (launch 2022-151), HTTP 200, 610 valid records, 609 rows inserted. **609 of the 14,854** "outside our feeds" objects gained a shared element set. The other 14 launches are built and scheduled but **switched off** pending review. No schema change.

---

## 1. Owner rules and where each is enforced

| Rule | Enforcement |
|---|---|
| Phone hotspot; never disable TLS checks | Requests use `httpx.AsyncClient()` with default verification. A test fails if `verify=False` appears anywhere in `pipeline/`. Verification has already refused a self-signed chain twice (§ 5). |
| Honest User-Agent | Unchanged `Ephemeris/0.3 (orbital-awareness research prototype; python-httpx)`; tested (no browser string). |
| One launch per tick via `gp.php?INTDES=<yyyy-nnn>&FORMAT=json` | `celestrak_omm.launch_url`: strictly `yyyy-nnn` (no piece letter, no extra parameters; tested). Ledger `feed_group = 'intdes:<yyyy-nnn>'`. Still one job per tick. |
| 1999-025 last | `scheduler.LAUNCH_ORDER`: Step 16 order with 1999-025 moved from 5th to 15th. |
| Re-fetch a launch only after 72 h | `Job(…, "launch", 72 h)`. An attempt that CelesTrak answered with HTTP 200 (data, empty or not parseable) counts as done for 72 h, unless our own write failed. |
| Stop everything on any 403 or 429 | For a launch, **any** 403, including CelesTrak's "not updated", or any 429 sets `ingestion_scheduler.halted_at`. All jobs then stop until the owner clears it. The group rule is unchanged ("not updated" on a group stays normal). |
| No retry within 2 hours of a failure | After any other failed launch attempt (network, TLS, 5xx, failed write), **no launch request at all** for 2 h. Other feeds are not blocked. |
| Shared scope only | Same path as groups: `write_validated(…)` with `source='celestrak'`. Tested: no source override, no Space-Track code in the scheduler. Live: `tle_history` rows with any other source: 0 before, 0 after. |
| No other live request | The first tick ran with `--once --launches-only`, so no other feed could be chosen. |
| Do not touch the schema | No migration. Only new `feed_group` values in existing columns; the switch is an environment variable. |

**Own kill switch.** Launch jobs also need `EPHEMERIS_SCHEDULER_LAUNCHES=true`, on top of `EPHEMERIS_SCHEDULER_ENABLED` and the DB flag. It is **not** set in `backend/.env`, so the 30-minute Task Scheduler ticks never run a launch. The first tick set it for that one process only. Launches run only when no other job is due, so `active`, the daily groups and SATCAT keep priority.

## 2. Code

| File | Change |
|---|---|
| `pipeline/celestrak_omm.py` | `launch_url`, `is_launch_feed`, `feed_url` (group or `intdes:`); `fetch_group` uses `feed_url` |
| `pipeline/run.py` | `run_group` uses `feed_url` (same fetch → validate → normalize, same 2-h guard) |
| `pipeline/scheduler.py` | 15 launch jobs, launch switch, priority, 72 h / 2 h rules, halt on any 403/429, `--launches-only` |
| `backend/routers/ingestion.py` | `GET /ingestion/scheduler` adds `launches_enabled`, `launch_backoff_until`, `launch_next_due` (read-only) |
| `tools/scheduler/launch_dry_run.py` | Dry run: live state read read-only, mocked transport, schedule and failure scenarios |
| `tools/scheduler/launch_coverage.py` | Read-only before/after snapshot |
| `tests/pipeline/test_scheduler_launches.py` (19 tests), `tests/pipeline/test_scheduler.py` (fake returns the two new ledger fields) | |

## 3. Dry run (no network, read-only database)

Output: `logs/step17_launch_dry_run.json`. The live list matched the Step 16 plan exactly:

| # | Launch | Outside our feeds | With a set before | Example |
|---:|---|---:|---:|---|
| 1 | 2022-151 | 611 | 0 | CZ-6A DEB |
| 2 | 2024-140 | 574 | 0 | CZ-6A DEB |
| 3 | 1981-053 | 401 | 0 | COSMOS 1275 |
| 4 | 2000-055 | 354 | 0 | NOAA 16 |
| 5 | 1970-025 | 265 | 0 | NIMBUS 4 |
| 6 | 1975-052 | 221 | 0 | DELTA 1 DEB |
| 7 | 2018-079 | 214 | 0 | ATLAS 5 CENTAUR DEB |
| 8 | 1965-027 | 210 | 0 | OPS 4682 DEB |
| 9 | 1973-086 | 197 | 0 | DELTA 1 DEB |
| 10 | 1961-015 | 184 | 0 | SOLRAD 3 & INJUN 1 |
| 11 | 2011-037 | 180 | 0 | FREGAT DEB |
| 12 | 1976-077 | 174 | 0 | DELTA 1 DEB |
| 13 | 1992-093 | 163 | 0 | COSMOS 2227 |
| 14 | 1974-089 | 159 | 0 | INTASAT |
| 15 | 1999-025 | 318 | 1 | CZ-4B DEB |
| | **Total** | **4,225** | **1** | |

**Simulated schedule** (from 2026-11-27 14:00 UTC, ticks every 30 min, launches on):
- Launches filled every tick where nothing else was due.
- `active` (3-hourly), `fengyun-1c-debris`, `cosmos-2251-debris` and `iridium-33-debris` took their usual turns.
- Launch 1 at 14:30 UTC, launch 15 (1999-025) at 00:00 UTC on 28 Nov: about 10 h for the first pass.
- 15 mocked requests, all `https`, each one INTDES URL with the honest User-Agent.

**Scenarios:**
- *429 on the third launch:* halted at once; the next tick reports `halted`; **0** further requests.
- *Network error on the first launch:* the following three ticks were idle ("launches paused until 16:30 UTC"). The next launch came at 16:30, while `active` still ran on time.

## 4. First live tick

Run at 2026-11-27 13:40:24 UTC, 20 min before the next Task Scheduler tick:

```
EPHEMERIS_SCHEDULER_LAUNCHES=true venv/Scripts/python.exe -u -m pipeline.scheduler --once --launches-only
```

The switch was set for this one process; `backend/.env` is unchanged. Exit 0 after 6 s. Log: `logs/step17_first_tick.log`.

**Ledger** (run `intdes:2022-151`):

| id | Stage | Status | HTTP | Received | Valid | Rejected | Inserted | Newest epoch (UTC) |
|---:|---|---|---:|---:|---:|---:|---:|---|
| 118 | fetch | success | 200 | 610 | | | | |
| 119 | validate | success | | 610 | 610 | 0 | | 2026-11-27 07:36:31 |
| 120 | normalize | success | | 610 | 610 | 0 | **609** | 2026-11-27 07:36:31 |

Request URL: `https://celestrak.org/NORAD/elements/gp.php?INTDES=2022-151&FORMAT=json`. Scheduler: not halted; `last_tick_result` = success, HTTP 200.

**Counts** (`logs/step17_coverage_before.json` → `_after.json`, both read-only):

| Item | Before | After | Change |
|---|---:|---:|---:|
| Of the 14,854, with a shared element set | 1 | **610** | **+609** |
| … of launch 2022-151's 611 | 0 | 609 | +609 |
| `entities` | 71,334 | 71,334 | 0 (all already catalogued) |
| `tle_history` | 768,130 | 768,739 | +609 |
| `tle_history`, source `celestrak` | 768,130 | 768,739 | +609 |
| `tle_history`, any other source | 0 | 0 | 0 |
| `ingestion_runs` max id | 117 | 120 | +3 |

One of the 610 records was a same-epoch duplicate of a row already stored, and was skipped. 2 of launch 2022-151's 611 objects did not gain a set; 1 of the 611 has a decay date in our SATCAT copy. Which records the 2 correspond to was not checked. 2022-151 is next due 2026-11-30 13:40 UTC (72 h).

## 5. Findings

1. **TLS interception seen on this network.** Ledger rows 76 (2026-11-26 06:05 UTC) and 114 (2026-11-27 09:30 UTC, `active`) failed with `CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain`. Something on the path to celestrak.org presented its own certificate: a captive portal, a hotspot filter, or interception. Verification refused it and nothing was stored. The 13:31 and 13:40 UTC requests verified normally. A launch hitting this fails closed, is recorded, and pauses launches for 2 h. It does **not** halt the scheduler, because it is not a 403 or 429.
2. **Ingestion status DEGRADED** at the time of the tick, from row 113 (`fengyun-1c-debris`, 08:10 UTC, "All connection attempts failed"). The existing schedule retries it; launch rows become supplementary feeds in the status (freshness still comes from `active` only).
3. **`docs/internal/scheduler.md` is not updated in this commit.** The behaviour is described in the `pipeline/scheduler.py` docstring and here.

## 6. Tests and build

530/530 offline (`tools/run_tests.py`, with `ENABLE_BACKGROUND_JOBS=false SEED_DEMO_DATA=false`): 511 before plus 19 new. Frontend build OK.

## 7. Enabling the remaining 14 launches (owner)

- **Every 30-minute tick (one launch per tick, when nothing else is due):** `printf '\nEPHEMERIS_SCHEDULER_LAUNCHES=true\n' >> backend/.env`. The next tick picks it up; the first pass takes about 7–10 h if the laptop stays awake.
- **One launch at a time, by hand:** `EPHEMERIS_SCHEDULER_LAUNCHES=true venv/Scripts/python.exe -u -m pipeline.scheduler --once --launches-only`.
- **Off again:** remove that line or set it to `false`. Launches stop at the next tick; the other feeds are unaffected.
- **Check:** `venv/Scripts/python.exe -m pipeline.scheduler --status` (`launches_enabled`, `launch_next_due`, `launch_backoff_until`, `halted_at`).
- **After a halt** (any 403/429): read `halted_reason`, then clear it with `UPDATE ingestion_scheduler SET halted_at = NULL, halted_reason = NULL, updated_by = 'owner' WHERE id = 1;`.
