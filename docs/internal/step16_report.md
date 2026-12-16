# Step 16 report (2026-11-26)

## 1. Space-Track ISS dry run: done

| Item | Value |
|---|---|
| Command | `python -m pipeline.run --spacetrack-gp --norad 25544 --dry-run`, with `SPACETRACK_ENABLED=true` set for this one process only (`backend/.env` unchanged) |
| Time | 2026-11-26 07:10:38 UTC (UTC minute 10, inside the 10–20 window; first Space-Track query ever, so the hourly guard passed) |
| Calls | login 200 → query 200 → logout 200 |
| Returned | 1 record, 1,133 bytes, 1 valid, 0 rejected |
| Object | ISS (ZARYA), NORAD 25544 |
| Space-Track epoch | 2026-11-25 21:53:31 UTC |
| Our newest (CelesTrak) | 2026-11-25 03:19:07 UTC, so Space-Track's set is 18.6 h newer |
| Would write | 1 new epoch; 0 same-epoch duplicates, 0 mismatches, 0 not in entities, 0 decayed |
| Ledger | `ingestion_runs` id **84** (fetch, `source='space-track'`, `feed_group='spacetrack-gp:25544'`, success 200, `detail.calls`, `dry_run: true`) and id **85** (validate, merge plan and object summary in `detail`) |
| Element writes | **None.** `tle_history WHERE source='space-track'` = 0 |
| Credential check | Every form of both values (raw, URL-encoded, form-encoded) was compared against every column of every Space-Track ledger row, every file in `logs/`, and the run's stdout/stderr. **None found.** Only key names were printed. |

The full pull is still blocked in code: `--spacetrack-gp` without `--norad` is refused, as is writing without `--dry-run`.

## 2. Private-data boundary: built

### Scope helper (`backend/data_scope.py`)

**Scopes.**

| Scope | Who | What it reads |
|---|---|---|
| `shared` | default, fail-safe | `tle_history_shared` |
| `owner` | only the authenticated user whose username equals `EPHEMERIS_OWNER_USER_ID` (unset means nobody) | `tle_history_owner` |

**Element-set SQL.**
- Every element-set read writes the token `__ELEMENTS__`. It goes through `scoped(conn, scope)`, which replaces the token with the scope's view at call time.
- A raw connection given that token fails loudly in SQL. That is the fail-safe.

**Before migration 010.**
- At startup, `initialise()` finds no views and zero Space-Track rows. Both scopes then read `tle_history_usable`, whose content is identical in that state.
- If Space-Track rows exist without the views, the API refuses to start.

**Writers.**
- The Space-Track writer refuses to insert anything until the 010 views exist.
- After 010, the CelesTrak writer stamps `celestrak_confirmed_at` when it delivers a set identical to a stored Space-Track row. That is one nullable timestamp, and the only update it may make.

### Every API path

| Path | Scope |
|---|---|
| `/entities/positions/bulk`, `/{id}/position`, `/{id}/history`, `/{id}/orbit_details`, `/norad/{n}/orbit_details` | From the Authorization header, read via the `Request`. The routes stay public in OpenAPI, so the rule "an Authorization parameter means protected" (`tests/test_auth_401`) still holds. Owner responses carry `Cache-Control: private, no-store`. |
| `/entities/positions/compact` (landing page), cache warm-up | Always `shared` |
| Positions caches: live, scrub, in-flight | Keyed by scope first |
| Alerts (`anomaly`, `conjunction`), catalogue counts, reports, case reports, cases, look-angle, catalogue breakdown | Always `shared` |
| Plan provided-trajectory screen and `/plan/screens` | Scope from the header. The result gets `data_scope` and `element_sources`. A screen that used any Space-Track row is `owner`. |
| `/plan/screens` list and get | Owner-only screens are filtered out for everyone else. Get returns **404**, not 403. |
| Plan PDF exports | `ensure_exportable()` returns 403 with the agreement text for owner data. Machine runs read only shared data, so the guard is a backstop. |
| Assistant | No element-set reads. Its answers come from the catalogue, alerts, cases and incidents, all shared. |

**Lint test** (`tests/test_data_scope.py`): fails on any `FROM`/`JOIN tle_history[_usable]` in `backend/`.
- Allowed: `data_scope.py` and the count-only `db_health_check.py`.
- One inline exception: the shared-restricted existence check in `catalog_breakdown.py`, marked `data-scope: count-only`.

### Oracle rule

`deployment_check()` runs in the API lifespan. With `EPHEMERIS_DEPLOYMENT=public`, the API refuses to start, with one line naming the reasons (never values), if any of these holds:
- `SPACETRACK_ENABLED=true`;
- the credentials are set;
- any `source='space-track'` row exists;
- any owner-only screen exists.

### Migration 010 (`db/migrations/010_private_data_boundary.sql` and `.down.sql`): NOT applied to live

What it adds:
- the `tle_history.celestrak_confirmed_at` column;
- re-expands `tle_history_usable`;
- the views `tle_history_shared` and `tle_history_owner`;
- the columns `plan_screen_results.data_scope` (`shared`/`owner`, with a CHECK constraint) and `element_sources`.

The scratch test (`ephemeris_scratch_010`, restored from the dump in section 4) found and fixed a real problem:
- **The problem.** `tle_history_usable` was created as `SELECT t.*` in 003b, so its column list was frozen. The first version of 010 failed because the new column was not visible through it.
- **The fix.** 010 now re-expands that view.
- **The down migration** drops and re-creates the view, and refuses to run if any private row or owner screen exists.
- **Sequence tested:** up, down, up, idempotent re-run. All OK; 698,000 rows in usable, shared and owner alike; 3 screens, all `shared`.
- **Smoke test in views mode** against scratch:
  - screening catalogue: 19,930 objects in both scopes;
  - no-element-set count: 15,816;
  - catalogue counts, the screen list and the public deployment check all work.

## 3. CelesTrak per-launch fetch: plan only

No request has been made.

**Query.** `https://celestrak.org/NORAD/elements/gp.php?INTDES=<yyyy-nnn>&FORMAT=json`. This is CelesTrak's documented per-launch query, in the same OMM JSON we already ingest, so it is shared data (`source='celestrak'`).

**Order.** Biggest first, by the number of the 14,854 "outside our feeds" objects each launch holds:

| # | Launch (INTDES) | Example object | Of the 14,854 | Debris | R/B | In orbit (whole launch) | Catalogued (whole launch) |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | 2022-151 | CZ-6A DEB | 611 | 610 | 1 | 611 | 802 |
| 2 | 2024-140 | CZ-6A DEB | 574 | 573 | 1 | 592 | 724 |
| 3 | 1981-053 | COSMOS 1275 | 401 | 399 | 1 | 401 | 480 |
| 4 | 2000-055 | NOAA 16 | 354 | 353 | 0 | 354 | 459 |
| 5 | 1999-025 | CZ-4B DEB | 318 | 316 | 1 | 2,315 | 3,537 |
| 6 | 1970-025 | NIMBUS 4 | 265 | 262 | 1 | 265 | 444 |
| 7 | 1975-052 | DELTA 1 DEB | 221 | 219 | 1 | 221 | 310 |
| 8 | 2018-079 | ATLAS 5 CENTAUR DEB | 214 | 213 | 1 | 215 | 216 |
| 9 | 1965-027 | OPS 4682 DEB | 210 | 208 | 0 | 210 | 210 |
| 10 | 1973-086 | DELTA 1 DEB | 197 | 195 | 1 | 197 | 223 |
| 11 | 1961-015 | SOLRAD 3 & INJUN 1 | 184 | 181 | 1 | 184 | 319 |
| 12 | 2011-037 | FREGAT DEB | 180 | 179 | 0 | 181 | 355 |
| 13 | 1976-077 | DELTA 1 DEB | 174 | 172 | 1 | 174 | 186 |
| 14 | 1992-093 | COSMOS 2227 | 163 | 161 | 1 | 163 | 288 |
| 15 | 1974-089 | INTASAT | 159 | 156 | 1 | 160 | 188 |
| | **Total** | | **4,225** | | | | |

Request URLs: `…/gp.php?INTDES=2022-151&FORMAT=json`, `…INTDES=2024-140…`, and so on, in the order above.

**Caveat on 1999-025** (Fengyun 1C). The query returns the whole launch, about 2,300 in-orbit objects. About 2,000 of those are already ingested from the `fengyun-1c-debris` group, so they arrive as same-epoch duplicates and are skipped. Only the 318 are new. The request is still worthwhile, but it is the largest response in the list.

**Scheduler fit (to build after approval).**

- **Jobs.** 15 new jobs, `Job("intdes:<yyyy-nnn>", "launch", every=24 h)`.
- **Order and pace.** `JOBS` holds them biggest first. One job per tick, as today. A new job is due at once, but each tick runs one job, so the first pass takes at least 15 ticks.
- **Interleaving.** `active` keeps priority whenever it is due.
- **Guards.** The 2-hour retry guard applies after any incomplete attempt. 403 or 429 halts; 5xx ends the tick. The existing kill switches apply.
- **Response handling.** CelesTrak's "not updated since your last download" 403 is recorded as `not_modified`, as for groups.
- **Ledger.** `feed_group='intdes:<yyyy-nnn>'`, `element_format='OMM'`.
- **Merge.** The existing `write_validated` path. Newest epoch wins, and same-epoch duplicates are skipped.
- **Measuring coverage.** Before and after each launch's first run, count how many of that launch's "outside our feeds" objects now have a usable set. It cannot be known before fetching: some are lost, or have no public elements.

## 4. SATCAT raw file and migration 009

**Raw file retention.**
- The scheduler's daily `satcat` job now passes `raw_dir=celestrak_satcat.RAW_DIR`. The routine request itself keeps the file, so no extra request is needed.
- `keep_raw` prunes to the **newest 3** `satcat_YYYYMMDDTHHMMSSZ.csv` files. It only touches files matching that exact pattern.
- The next scheduled SATCAT request is about 06:25 UTC on 27 Nov; the last one succeeded at 06:25 UTC on 26 Nov, ledger 77, without a file.

**Fresh dump taken** (`D:\Downloads\backups\ephemeris_pre009_20261126.sql`):

| Check | Result |
|---|---|
| Size | 457,135,037 bytes |
| `CREATE TABLE` statements | 19 |
| Trailer | "PostgreSQL database dump complete" |

**Migration 009: NOT applied to live.** The SQL is shown again in the review message. It was tested again on the scratch copy, with an idempotent re-run.

The status columns are filled afterwards by `python -m pipeline.satcat_status_load` from the first raw file the scheduler saves.

## 5. Object panel

**The old label.** In the object header, the word "clear" was the button that clears the selection. It read like an alert status.

**The change.**
- The button is now **"deselect"** (aria-label "Deselect object").
- Next to it is an explicit alert status, built from the object's open-alert count and `/alerts/monitor-status`:

| State | Label |
|---|---|
| Monitors inactive, no open alerts | `no open alerts (monitors off)` |
| Monitors inactive, open alerts | `N open alerts (monitors off)` |
| Monitors running | `no open alerts` / `N open alerts` |
| Monitor status unavailable | `… (monitor status unknown)` |

The word "clear" is never used as a status.

## 6. Assistant wording

When every record behind an answer came from the curated incident corpus, the answer starts **"The records I have match these:"**. Claims like "Ephemeris records show / indicate", "according to Ephemeris records" and "the Ephemeris incident corpus shows" are removed.

| Path | How it is enforced |
|---|---|
| Offline | Uses the wording directly |
| LLM | The system prompt asks for it, and `finalize_answer` enforces it deterministically |
| Answers backed by catalogue, alert or case records | Unchanged |

## Tests and build

- 338 offline tests OK (`logs/step16_tests.log`).
- Frontend build passes.
- New test files and additions:
  - `tests/test_data_scope.py`;
  - in `tests/pipeline/test_spacetrack.py`: dry run, writer needs 010, CelesTrak confirm stamp;
  - in `tests/pipeline/test_satcat_status.py`: retention, scheduler `raw_dir`;
  - in `tests/assistant/test_retrieval_hybrid.py`: wording.

## Scratch database

`ephemeris_scratch_010` (009 and 010 applied) is kept for review. Drop it after approval:

```
docker exec ephemeris1-db psql -U ephemeris -d postgres -c "DROP DATABASE ephemeris_scratch_010"
```
