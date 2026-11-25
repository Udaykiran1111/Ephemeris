# Step 14 report (2026-11-25)

## 1. SATCAT with status columns: NOT FETCHED

The SATCAT request has not been made. The breakdown of the 14,854 objects
"outside our feeds" is therefore still open.

What happened:

- At 17:00 UTC the scheduler's own `satcat` request got HTTP 503 (ledger row 62).
- The single approved request was queued for 19:05 UTC, the first time the 2-hour guard allowed it.
- Claude Code stopped the waiting shell at about 18:24 UTC because the laptop was low on memory (about 2 GB free of 16 GB).
- No request was sent, and `data/raw/satcat/` does not exist.
- CelesTrak itself was serving again by then: `cosmos-2251-debris` returned 200 at 18:00 UTC (ledger rows 64–66).

Ready and tested, but not run against live:

| Piece | What it does |
|---|---|
| `pipeline/celestrak_satcat.py` + `python -m pipeline.run --satcat --keep-raw` | Same single request as today. Also saves the raw CSV to `data/raw/satcat/satcat_<UTC>.csv` (git-ignored), with its byte count and sha256 recorded in the fetch row's `detail.raw_file`. |
| `db/migrations/009_satcat_status_columns.sql` (+ `.down.sql`) | Adds `data_status_code`, `orbit_center`, `orbit_type` and `status_columns_updated_at` to `satcat_staging`. Tested on a scratch copy (up / down / up / rerun, 70,980 rows kept). **Not applied to live.** |
| `python -m pipeline.satcat_status_load --file <csv> --sha256 <hex>` | Runs UPDATE only, filling the three columns from the saved file. Never inserts or deletes. |
| `python -m pipeline.satcat_gap_report --satcat <csv> --ids logs/breakdown_before_satcat.json` | Puts each of the 14,854 objects into one bucket, with counts and 5 examples each. Offline and read-only. The buckets are: decayed per SATCAT / not in SATCAT / docked / not Earth orbit / lost (NCE) / NIE / NEA / public elements. |
| `python -m backend.catalog_breakdown --satcat <csv>` | Re-runs the full breakdown using the new file instead of the October partial cache. |

No element sets are fetched by any of these.

Note: the scheduler's own daily `satcat` job (next eligible about 19:00 UTC) still calls `run_satcat` without `raw_dir`. That routine request therefore does not keep the file.

There are two ways to get the file:
- Pass `raw_dir` in `pipeline/scheduler.py`. This is a one-line change: the routine request becomes the source and no extra request is made. It is not done, pending approval; the saved files would also need a retention rule.
- Run the single manual request with `--keep-raw` after the routine one, once the 2-hour guard has passed.

## 2. Plan report: objects not screened for lack of an element set

The report did not state this before; it does now.

- Every screen result, including the STALE gate, carries:
  - `freshness.no_element_set_not_screened`: the count of catalogued objects not decayed by the launch time that have no usable element set;
  - `not_screened_note`, worded: "Not screened: 15,821 catalogued object(s) … have no element set in Ephemeris, so their positions are unknown and they are not part of this result."
- The UI shows:
  - a row "No element set (not screened)" in the freshness table, showing "not recorded" for older stored screens;
  - the sentence above the unresolved banner.
- The verdict logic is unchanged.
- Tests: `tests/test_provided_screen.py::NoElementSetLine`.

## 3. Alias table and evaluation re-runs

`backend/object_aliases.py` holds 13 entries (limit 15). Each target was checked against the live catalogue.

| Alias | NORAD |
|---|---|
| Hubble, Hubble Space Telescope | 20580 (HST) |
| Space Station, International Space Station | 25544 (ISS) |
| Tiangong, Tiangong Space Station, Chinese Space Station | 48274 (CSS Tianhe) |
| Webb, James Webb Space Telescope | 50463 (JWST) |
| Chandra, Chandra X-ray Observatory | 25867 (CXO) |
| Fermi, Fermi Gamma-ray Space Telescope | 33053 (GLAST) |

How aliases are matched:

- An alias matches only the whole object name a question asks about. A substring never matches.
- The LLM entity tool resolves aliases first.
- The LLM tool's name lookup now spells "Kosmos" as "COSMOS", as the offline path already did.

Offline re-run on the live database:

- Main set: 25/25, unchanged.
- Held-out set v2: 13/14, precision 0.90, recall 1.00.
  - H09 (Hubble) is now expected to be found and is found. v1 expected "not found"; the change is recorded in the file.
  - The one remaining false positive is H14, as in Step 13.
- Side note: "Tell me about the Chinese space station" now returns NORAD 48274. It also returns the SJ-21 incident record, which mentions "Chinese"; that is noise but harmless.

## 4. Evaluation sets through the real LLM path (Gemini 2.5 Flash)

The budget was 40 calls; 39 were used. The two sets were interleaved and called with no offline fallback.

Gemini returned 429 RESOURCE_EXHAUSTED (account quota) from the third question on. The first version of the harness kept going after a 429, so 24 calls were spent on errors. It now stops at the first 429.

Only 7 questions completed:

| Question | Offline | LLM | Difference |
|---|---|---|---|
| F01 ISS modules | found, NORAD 25544 | found: NORAD 49044, 25544, 26700, 62376, 41756 | LLM answer is broader, still grounded |
| F02 NORAD 25544 | found | found | none |
| H01 "tell me about kosmos 1408" | found, NORAD 13552 + nudol-2021 | **not found** | The LLM tool's ILIKE lookup did not apply KOSMOS→COSMOS. Fixed in `_execute_entity_details`; not re-checked with the LLM because the budget is used up. |
| H02 NORAD 25730 | found | found | none |
| H14, F15, F16 | same outcome | same outcome | none |

The other 32 questions were not evaluated through the LLM. The comparison is therefore incomplete.

## 5. Cleanup (done)

- **Dumps:** all 9 dumps in `D:\Downloads\backups` passed the check: each contains CREATE TABLE and the "dump complete" trailer, and their timestamps are unchanged from 23–24 Nov.
- **Live DB:** `backend/.env` points only at `ephemeris`. Live counts after the cleanup:

  | Table | Rows |
  |---|---:|
  | entities | 71,294 |
  | tle_history | 680,932 |
  | alerts | 41,048 |
  | audit_log | 37,789 |

  The schema is at 008.
- **Scratch databases:** all five dropped. Only `ephemeris` and `postgres` remain.
- **Report zip:** `_to_delete/root/ephemeris_report.zip` was moved to `D:\Downloads\backups\`; its sha256 matched before and after the move.
- **`_to_delete/`:** removed. None of it was tracked by git.

## 6. Scheduler after the reboot

- The Windows task `\Ephemeris\IngestionTick` fires every 30 minutes and returns 0.
- DB flag: `enabled = true`, not halted.
- Last successful run per job:

  | Job | Last success | Notes |
  |---|---|---|
  | `cosmos-2251-debris` | 18:00 UTC | 582 received, 406 rows inserted |
  | `active` | 06:10 UTC | The laptop was off until the reboot at 16:14 UTC (21:44 IST). |

- After the reboot, CelesTrak returned 503 to three requests: `active` at 16:30, `satcat` at 17:00 and `fengyun-1c-debris` at 17:30. Each 503 ended that tick without halting the scheduler, as designed.
- Next due, under the 2-hour retry guard:

  | Job | Earliest retry (UTC) |
  |---|---|
  | `active` | ~18:30 |
  | `satcat` | ~19:00 |
  | `fengyun-1c-debris` | ~19:30 |

  The scheduler runs one job per tick.
