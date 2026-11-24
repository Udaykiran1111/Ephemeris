# Step 8c-2 — SATCAT decay-date refresh, screens re-run, layout fixes

Date: 2026-11-24. Owner-approved: one SATCAT request to update decay dates; the 14-day rule unchanged;
nothing excluded.

## Fetch
- One request: `GET https://celestrak.org/pub/satcat.csv`, User-Agent
  `Ephemeris/0.3 (orbital-awareness research prototype; python-httpx)`, no retry, no cached fallback.
  Command: `python -m pipeline.run --satcat` (`pipeline/celestrak_satcat.py`).
- The legacy loader (`ingestion/satcat_bulk.py`) was not used: it retries 5 times, sends a browser-like
  User-Agent, falls back silently to a cached CSV, and rewrites object types/status and inserts entities.
- Scope: `entities.decay_date` (+ `satcat_updated_at`) only, where SATCAT has a decay date that differs.
  Never clears a date (counted only), never inserts, no other columns. No element-set group fetched.
- Ledger (`ingestion_runs` 7–9, feed_group `satcat`, element_format NULL): fetch success HTTP 200;
  validate 71,424 rows, 0 rejected (sanity floor 25,000); normalize 126 rows.
- `pipeline/status.py` now reads element-set rows only (`element_format IS NOT NULL`), so a SATCAT run
  never makes the catalogue look fresher. Status after: OK (last success unchanged, 06:36 UTC).

## Before / after (pre-fetch dump `D:\Downloads\backups\ephemeris_presatcat_20261124_174309.sql`,
414,900,922 bytes, 16 `CREATE TABLE`, "dump complete" trailer)
| table | before | after |
|---|---|---|
| entities with decay_date | 35,701 | 35,826 (+125) |
| ingestion_runs | 6 | 9 |
| alerts, tle_history, entities, cases, audit_log, element_set_quarantine, satcat_staging | unchanged | unchanged |
Newly decayed 125, decay date changed 1, would-clear 0, SATCAT rows not in our entities 132 (not inserted).

## Screens re-run (same synthetic examples as the UI)
| | before refresh | after refresh |
|---|---|---|
| 550 km: decayed excluded / >14 d stale / cannot propagate | 183 / 122 / 61 | 281 / 25 / 0 |
| 550 km verdict | CANNOT_SCREEN | CANNOT_SCREEN (25 stale) |
| 3,000 km: >14 d stale | 174 | 77 |
| 3,000 km verdict | CANNOT_SCREEN | CANNOT_SCREEN (77 stale) |
The 550 km screen now also lists two objects inside the 75 km radius (SJ-6 03A 52.4 km, STARLINK-31210
68.6 km), shown with the CANNOT_SCREEN verdict.

## Objects still blocking (newest element set > 14 d at screen time; SATCAT: not decayed)
Reason for every row: newest usable element set older than the 14-day freshness boundary. Pattern: debris,
rocket bodies and non-operational payloads, which are not in the only refreshed feed (`active`). One row
(60014) is operational in SATCAT. Perigee from the newest element set.

| NORAD | Name | Type | Last element epoch (UTC) | Age d | Perigee km | SATCAT ops | Blocks |
|---|---|---|---|---|---|---|---|
| 36467 | COSMOS 2251 DEB | debris | 2026-07-17 19:53 | 129.7 | 530 | - | 550 + 3000 |
| 47071 | COSMOS 2251 DEB | debris | 2026-07-24 07:21 | 123.2 | 642 | - | 550 + 3000 |
| 69738 | CZ-4B R/B | rocket_body | 2026-07-30 00:34 | 117.5 | 650 | - | 550 + 3000 |
| 69793 | 2026-152B | rocket_body | 2026-08-02 14:34 | 113.9 | 354 | - | 550 + 3000 |
| 60511 | FLOCK 4BE-2 | payload | 2026-08-03 19:03 | 112.7 | 389 | - | 550 + 3000 |
| 36423 | COSMOS 2251 DEB | debris | 2026-08-07 08:25 | 109.2 | 475 | - | 550 + 3000 |
| 69974 | CZ-10B R/B | rocket_body | 2026-08-09 05:53 | 107.3 | 540 | - | 550 + 3000 |
| 60014 | 2024-110C | payload | 2026-08-24 07:03 | 92.2 | 565 | + | 550 + 3000 |
| 66714 | FLOCK 4H-11 | payload | 2026-08-27 03:59 | 89.3 | 490 | - | 550 + 3000 |
| 58318 | FLOCK 4Q-7 | payload | 2026-08-27 06:02 | 89.3 | 385 | - | 550 + 3000 |
| 58282 | FLOCK 4Q-27 | payload | 2026-08-27 16:38 | 88.8 | 383 | - | 550 + 3000 |
| 58280 | FLOCK 4Q-28 | payload | 2026-08-28 05:06 | 88.3 | 388 | - | 550 + 3000 |
| 46979 | IRIDIUM 33 DEB | debris | 2026-09-05 19:29 | 79.7 | 489 | - | 550 + 3000 |
| 62621 | FLOCK 4G-13 | payload | 2026-09-08 19:15 | 76.7 | 387 | - | 550 + 3000 |
| 58273 | FLOCK 4Q-11 | payload | 2026-09-17 18:41 | 67.7 | 393 | - | 550 + 3000 |
| 31631 | FENGYUN 1C DEB | debris | 2026-09-23 03:16 | 62.4 | 453 | - | 550 + 3000 |
| 47029 | FENGYUN 1C DEB | debris | 2026-10-27 22:04 | 27.6 | 449 | - | 550 + 3000 |
| 46971 | IRIDIUM 33 DEB | debris | 2026-10-30 10:02 | 25.1 | 497 | - | 550 + 3000 |
| 37061 | FENGYUN 1C DEB | debris | 2026-11-06 05:29 | 18.3 | 598 | - | 550 + 3000 |
| 32217 | FENGYUN 1C DEB | debris | 2026-11-07 15:24 | 16.9 | 564 | - | 550 + 3000 |
| 37595 | FENGYUN 1C DEB | debris | 2026-11-07 23:06 | 16.5 | 585 | - | 550 + 3000 |
| 37006 | FENGYUN 1C DEB | debris | 2026-11-08 01:13 | 16.5 | 545 | - | 550 + 3000 |
| 33599 | FENGYUN 1C DEB | debris | 2026-11-08 08:16 | 16.2 | 380 | - | 550 + 3000 |
| 40235 | COSMOS 2251 DEB | debris | 2026-11-09 20:40 | 14.6 | 641 | - | 550 + 3000 |
| 40239 | COSMOS 2251 DEB | debris | 2026-11-10 09:19 | 14.1 | 624 | - | 550 + 3000 |
| 32364 | FENGYUN 1C DEB | debris | 2026-07-14 18:40 | 132.7 | 752 | - | 3000 |
| 37275 | COSMOS 2251 DEB | debris | 2026-07-23 09:09 | 124.1 | 661 | - | 3000 |
| 69818 | CZ-6A R/B | rocket_body | 2026-08-03 14:20 | 112.9 | 654 | - | 3000 |
| 69868 | CZ-8A R/B | rocket_body | 2026-08-03 21:49 | 112.6 | 657 | - | 3000 |
| 69973 | CZ-10B DEB | debris | 2026-08-09 09:01 | 107.1 | 804 | - | 3000 |
| 38131 | FENGYUN 1C DEB | debris | 2026-08-13 17:22 | 102.8 | 737 | - | 3000 |
| 37701 | FENGYUN 1C DEB | debris | 2026-09-11 02:37 | 74.4 | 708 | - | 3000 |
| 65544 | YAOGAN-40 03A | debris | 2026-09-18 12:18 | 67.0 | 792 | - | 3000 |
| 38125 | FENGYUN 1C DEB | debris | 2026-10-01 09:49 | 54.1 | 835 | - | 3000 |
| 47003 | FENGYUN 1C DEB | debris | 2026-10-01 13:21 | 54.0 | 848 | - | 3000 |
| 38495 | FENGYUN 1C DEB | debris | 2026-10-11 19:22 | 43.7 | 813 | - | 3000 |
| 36008 | COSMOS 2251 DEB | debris | 2026-10-13 02:40 | 42.4 | 681 | - | 3000 |
| 49271 | FREGAT DEB | debris | 2026-10-18 04:12 | 37.3 | 745 | - | 3000 |
| 31986 | FENGYUN 1C DEB | debris | 2026-10-24 04:27 | 31.3 | 753 | - | 3000 |
| 40999 | FENGYUN 1C DEB | debris | 2026-10-26 22:29 | 28.6 | 834 | - | 3000 |
| 31240 | FENGYUN 1C DEB | debris | 2026-10-27 06:00 | 28.3 | 827 | - | 3000 |
| 37476 | FENGYUN 1C DEB | debris | 2026-10-28 01:36 | 27.4 | 847 | - | 3000 |
| 38148 | FENGYUN 1C DEB | debris | 2026-10-28 14:11 | 26.9 | 791 | - | 3000 |
| 35887 | COSMOS 2251 DEB | debris | 2026-10-29 05:42 | 26.3 | 668 | - | 3000 |
| 31467 | FENGYUN 1C DEB | debris | 2026-10-29 08:52 | 26.1 | 781 | - | 3000 |
| 36656 | FENGYUN 1C DEB | debris | 2026-10-31 09:14 | 24.1 | 807 | - | 3000 |
| 34813 | COSMOS 2251 DEB | debris | 2026-11-01 02:04 | 23.4 | 726 | - | 3000 |
| 36675 | FENGYUN 1C DEB | debris | 2026-11-04 21:16 | 19.6 | 715 | - | 3000 |
| 33646 | FENGYUN 1C DEB | debris | 2026-11-04 23:00 | 19.6 | 795 | - | 3000 |
| 36719 | FENGYUN 1C DEB | debris | 2026-11-05 03:13 | 19.4 | 712 | - | 3000 |
| 31988 | FENGYUN 1C DEB | debris | 2026-11-05 08:37 | 19.2 | 774 | - | 3000 |
| 32360 | FENGYUN 1C DEB | debris | 2026-11-06 05:56 | 18.3 | 729 | - | 3000 |
| 41007 | FENGYUN 1C DEB | debris | 2026-11-06 09:07 | 18.1 | 815 | - | 3000 |
| 37439 | FENGYUN 1C DEB | debris | 2026-11-06 12:06 | 18.0 | 786 | - | 3000 |
| 32457 | FENGYUN 1C DEB | debris | 2026-11-06 21:59 | 17.6 | 834 | - | 3000 |
| 37292 | COSMOS 2251 DEB | debris | 2026-11-07 00:25 | 17.5 | 726 | - | 3000 |
| 39540 | FENGYUN 1C DEB | debris | 2026-11-07 00:56 | 17.5 | 820 | - | 3000 |
| 37588 | FENGYUN 1C DEB | debris | 2026-11-07 07:35 | 17.2 | 783 | - | 3000 |
| 35168 | FENGYUN 1C DEB | debris | 2026-11-07 11:20 | 17.0 | 750 | - | 3000 |
| 31320 | FENGYUN 1C DEB | debris | 2026-11-08 06:17 | 16.2 | 741 | - | 3000 |
| 33647 | FENGYUN 1C DEB | debris | 2026-11-08 07:17 | 16.2 | 751 | - | 3000 |
| 32242 | FENGYUN 1C DEB | debris | 2026-11-08 08:08 | 16.2 | 825 | - | 3000 |
| 33747 | FENGYUN 1C DEB | debris | 2026-11-08 12:55 | 16.0 | 766 | - | 3000 |
| 49389 | FENGYUN 1C DEB | debris | 2026-11-08 18:05 | 15.8 | 790 | - | 3000 |
| 36743 | FENGYUN 1C DEB | debris | 2026-11-08 20:43 | 15.6 | 754 | - | 3000 |
| 32088 | FENGYUN 1C DEB | debris | 2026-11-09 02:37 | 15.4 | 800 | - | 3000 |
| 31499 | FENGYUN 1C DEB | debris | 2026-11-09 03:23 | 15.4 | 696 | - | 3000 |
| 31049 | FENGYUN 1C DEB | debris | 2026-11-09 05:39 | 15.3 | 842 | - | 3000 |
| 32138 | FENGYUN 1C DEB | debris | 2026-11-09 07:51 | 15.2 | 709 | - | 3000 |
| 37690 | FENGYUN 1C DEB | debris | 2026-11-09 20:50 | 14.6 | 803 | - | 3000 |
| 33697 | FENGYUN 1C DEB | debris | 2026-11-10 02:29 | 14.4 | 790 | - | 3000 |
| 36451 | COSMOS 2251 DEB | debris | 2026-11-10 02:49 | 14.4 | 695 | - | 3000 |
| 36459 | COSMOS 2251 DEB | debris | 2026-11-10 03:18 | 14.4 | 715 | - | 3000 |
| 35121 | FENGYUN 1C DEB | debris | 2026-11-10 07:54 | 14.2 | 763 | - | 3000 |
| 31246 | FENGYUN 1C DEB | debris | 2026-11-10 08:16 | 14.2 | 759 | - | 3000 |
| 36694 | FENGYUN 1C DEB | debris | 2026-11-10 09:47 | 14.1 | 747 | - | 3000 |
| 36230 | FENGYUN 1C DEB | debris | 2026-11-10 10:08 | 14.1 | 823 | - | 3000 |

## Layout fixes
- Plan tab left column fits a 1000-px window (compact cards, 128-px editor, short simulator note with the
  flag in a tooltip); card A header and the note are no longer clipped.
- Time bar label reserves two lines (28 px): identical element height Live vs scrubbed (235 px at 2×).

## Tests
`tests/pipeline/test_satcat_decay.py` (5): one request per run (403/404/empty/bad header recorded and
stop), sanity floor, decay-date-only and never-clear, interval guard, status queries ignore SATCAT rows.
176/176 offline; frontend build. Screenshots `logs/screenshots/8c2_*.png`.
