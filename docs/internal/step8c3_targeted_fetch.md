# Step 8c-3 — Targeted element-set fetch for the screening blockers

Date: 2026-11-24. Owner-approved: one request per group for the groups covering the 77 blockers in
`docs/internal/step8c2_satcat_refresh.md`. 14-day rule unchanged; nothing excluded.

## Requests (4; OMM pipeline, User-Agent `Ephemeris/0.3 (orbital-awareness research prototype; python-httpx)`,
no retry, no cache fallback; `python -m pipeline.run --group <g>`)
| group | URL | HTTP | received / valid / rejected | new element sets |
|---|---|---|---|---|
| fengyun-1c-debris | https://celestrak.org/NORAD/elements/gp.php?GROUP=fengyun-1c-debris&FORMAT=json | 200 | 1,990 / 1,990 / 0 | 1,179 |
| cosmos-2251-debris | https://celestrak.org/NORAD/elements/gp.php?GROUP=cosmos-2251-debris&FORMAT=json | 200 | 582 / 582 / 0 | 358 |
| iridium-33-debris | https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-33-debris&FORMAT=json | 200 | 109 / 109 / 0 | 64 |
| planet | https://celestrak.org/NORAD/elements/gp.php?GROUP=planet&FORMAT=json | 200 | 136 / 136 / 0 | 44 |
Ledger: `ingestion_runs` 10–21 (fetch/validate/normalize per group). `planet` added to KNOWN_GROUPS.
Pre-mapping (before the requests): 68 of 77 blockers mapped to these groups by name; 9 covered by none
(69738, 69793, 69974, 60014 — these four block 550 km — and 69818, 69868, 69973, 65544, 49271).

## Before / after (pre-fetch dump `D:\Downloads\backups\ephemeris_pregroups_20261124_175921.sql`,
414,906,974 bytes, 16 `CREATE TABLE`, "dump complete" trailer; snapshots `counts_{before,after}_groups.json`)
| | before | after |
|---|---|---|
| tle_history (usable) | 660,318 (660,317) | 661,963 (661,962) |
| entities | 71,292 | 71,293 (+1: NORAD 101413 FENGYUN 1C DEB, new in the feed) |
| ingestion_runs | 9 | 21 |
| alerts, cases, audit_log, quarantine, satcat_staging, decay dates | — | unchanged |
| in-orbit with current elements (≤ 3 d) | 18,863 | 18,990 (+127) |
| in-orbit with stale elements | 782 | 656 (−126) |
| active tier (total / current / stale / none) | 17,149 / 16,487 / 97 / 565 | unchanged |

## Ingestion status and freshness claims (owner check 3)
- Changed before the fetch: `pipeline/status.py` takes `last_success_at` / `newest_epoch` from REQUIRED
  groups only (least fresh of them); other groups are listed under `supplementary_groups` with their own
  times and can never rescue a stale `active` (test added).
- After the fetch: state OK, last success still 06:36 UTC (the `active` run), the four groups listed as
  supplementary. Before the change, "last success" would have jumped to 12:29 UTC (the debris run).
- "Current elements" is per object (newest element set ≤ 3 d); the +127 are objects whose own element
  sets are now current. The active tier is unchanged.

## Screens re-run
| | blockers before | blockers after | verdict |
|---|---|---|---|
| 550 km | 25 | 24 | CANNOT_SCREEN |
| 3,000 km | 77 | 72 | CANNOT_SCREEN |
No longer blocking: 31320, 33646, 36675, 37006, 38148. The 550 km screen lists one object inside the 75 km
radius (STARLINK-30411, 73.1 km at t+285 s), shown with the CANNOT_SCREEN verdict.

## Objects still blocking
Membership: the pipeline upserts every valid feed record with `last_seen = now()` (duplicates included);
the SATCAT stage never sets `last_seen`; so `last_seen` after the 12:29 UTC group runs = in a fetched feed.
Summary: in a fetched feed but CelesTrak's newest element set is the same old one: 42; expected group but
absent from its feed: 21; covered by no fetched group: 9.

| NORAD | Name | Type | Last element epoch (UTC) | Age d | Blocks | Expected group | In a fetched feed | Reason |
|---|---|---|---|---|---|---|---|---|
| 36467 | COSMOS 2251 DEB | debris | 2026-07-17 19:53 | 129.7 | 550 + 3000 | cosmos-2251-debris | no | not in the 'cosmos-2251-debris' feed; newest element set > 14 d |
| 47071 | COSMOS 2251 DEB | debris | 2026-07-24 07:21 | 123.2 | 550 + 3000 | cosmos-2251-debris | no | not in the 'cosmos-2251-debris' feed; newest element set > 14 d |
| 69738 | CZ-4B R/B | rocket_body | 2026-07-30 00:34 | 117.5 | 550 + 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 69793 | 2026-152B | rocket_body | 2026-08-02 14:34 | 113.9 | 550 + 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 60511 | FLOCK 4BE-2 | payload | 2026-08-03 19:03 | 112.7 | 550 + 3000 | planet | no | not in the 'planet' feed; newest element set > 14 d |
| 36423 | COSMOS 2251 DEB | debris | 2026-08-07 08:25 | 109.2 | 550 + 3000 | cosmos-2251-debris | no | not in the 'cosmos-2251-debris' feed; newest element set > 14 d |
| 69974 | CZ-10B R/B | rocket_body | 2026-08-09 05:53 | 107.3 | 550 + 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 60014 | 2024-110C | payload | 2026-08-24 07:03 | 92.2 | 550 + 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 66714 | FLOCK 4H-11 | payload | 2026-08-27 03:59 | 89.4 | 550 + 3000 | planet | no | not in the 'planet' feed; newest element set > 14 d |
| 58318 | FLOCK 4Q-7 | payload | 2026-08-27 06:02 | 89.3 | 550 + 3000 | planet | no | not in the 'planet' feed; newest element set > 14 d |
| 58282 | FLOCK 4Q-27 | payload | 2026-08-27 16:38 | 88.8 | 550 + 3000 | planet | no | not in the 'planet' feed; newest element set > 14 d |
| 58280 | FLOCK 4Q-28 | payload | 2026-08-28 05:06 | 88.3 | 550 + 3000 | planet | no | not in the 'planet' feed; newest element set > 14 d |
| 46979 | IRIDIUM 33 DEB | debris | 2026-09-05 19:29 | 79.7 | 550 + 3000 | iridium-33-debris | no | not in the 'iridium-33-debris' feed; newest element set > 14 d |
| 62621 | FLOCK 4G-13 | payload | 2026-09-08 19:15 | 76.7 | 550 + 3000 | planet | no | not in the 'planet' feed; newest element set > 14 d |
| 58273 | FLOCK 4Q-11 | payload | 2026-09-17 18:41 | 67.7 | 550 + 3000 | planet | no | not in the 'planet' feed; newest element set > 14 d |
| 31631 | FENGYUN 1C DEB | debris | 2026-09-23 03:16 | 62.4 | 550 + 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 47029 | FENGYUN 1C DEB | debris | 2026-10-27 22:04 | 27.6 | 550 + 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 46971 | IRIDIUM 33 DEB | debris | 2026-10-30 10:02 | 25.1 | 550 + 3000 | iridium-33-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 37061 | FENGYUN 1C DEB | debris | 2026-11-06 05:29 | 18.3 | 550 + 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 32217 | FENGYUN 1C DEB | debris | 2026-11-07 15:24 | 16.9 | 550 + 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 37595 | FENGYUN 1C DEB | debris | 2026-11-07 23:06 | 16.6 | 550 + 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 33599 | FENGYUN 1C DEB | debris | 2026-11-08 08:16 | 16.2 | 550 + 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 40235 | COSMOS 2251 DEB | debris | 2026-11-09 20:40 | 14.7 | 550 + 3000 | cosmos-2251-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 40239 | COSMOS 2251 DEB | debris | 2026-11-10 09:19 | 14.1 | 550 + 3000 | cosmos-2251-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 32364 | FENGYUN 1C DEB | debris | 2026-07-14 18:40 | 132.7 | 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 37275 | COSMOS 2251 DEB | debris | 2026-07-23 09:09 | 124.1 | 3000 | cosmos-2251-debris | no | not in the 'cosmos-2251-debris' feed; newest element set > 14 d |
| 69818 | CZ-6A R/B | rocket_body | 2026-08-03 14:20 | 112.9 | 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 69868 | CZ-8A R/B | rocket_body | 2026-08-03 21:49 | 112.6 | 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 69973 | CZ-10B DEB | debris | 2026-08-09 09:01 | 107.1 | 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 38131 | FENGYUN 1C DEB | debris | 2026-08-13 17:22 | 102.8 | 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 37701 | FENGYUN 1C DEB | debris | 2026-09-11 02:37 | 74.4 | 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 65544 | YAOGAN-40 03A | debris | 2026-09-18 12:18 | 67.0 | 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 38125 | FENGYUN 1C DEB | debris | 2026-10-01 09:49 | 54.1 | 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 47003 | FENGYUN 1C DEB | debris | 2026-10-01 13:21 | 54.0 | 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 38495 | FENGYUN 1C DEB | debris | 2026-10-11 19:22 | 43.7 | 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 36008 | COSMOS 2251 DEB | debris | 2026-10-13 02:40 | 42.4 | 3000 | cosmos-2251-debris | no | not in the 'cosmos-2251-debris' feed; newest element set > 14 d |
| 49271 | FREGAT DEB | debris | 2026-10-18 04:12 | 37.3 | 3000 | - | no | no fetched group covers it; newest element set > 14 d |
| 31986 | FENGYUN 1C DEB | debris | 2026-10-24 04:27 | 31.3 | 3000 | fengyun-1c-debris | no | not in the 'fengyun-1c-debris' feed; newest element set > 14 d |
| 40999 | FENGYUN 1C DEB | debris | 2026-10-26 22:29 | 28.6 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 31240 | FENGYUN 1C DEB | debris | 2026-10-27 06:00 | 28.3 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 37476 | FENGYUN 1C DEB | debris | 2026-10-28 01:36 | 27.5 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 35887 | COSMOS 2251 DEB | debris | 2026-10-29 05:42 | 26.3 | 3000 | cosmos-2251-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 31467 | FENGYUN 1C DEB | debris | 2026-10-29 08:52 | 26.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 36656 | FENGYUN 1C DEB | debris | 2026-10-31 09:14 | 24.1 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 34813 | COSMOS 2251 DEB | debris | 2026-11-01 02:04 | 23.4 | 3000 | cosmos-2251-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 36719 | FENGYUN 1C DEB | debris | 2026-11-05 03:13 | 19.4 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 31988 | FENGYUN 1C DEB | debris | 2026-11-05 08:37 | 19.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 32360 | FENGYUN 1C DEB | debris | 2026-11-06 05:56 | 18.3 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 41007 | FENGYUN 1C DEB | debris | 2026-11-06 09:07 | 18.1 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 37439 | FENGYUN 1C DEB | debris | 2026-11-06 12:06 | 18.0 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 32457 | FENGYUN 1C DEB | debris | 2026-11-06 21:59 | 17.6 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 37292 | COSMOS 2251 DEB | debris | 2026-11-07 00:25 | 17.5 | 3000 | cosmos-2251-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 39540 | FENGYUN 1C DEB | debris | 2026-11-07 00:56 | 17.5 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 37588 | FENGYUN 1C DEB | debris | 2026-11-07 07:35 | 17.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 35168 | FENGYUN 1C DEB | debris | 2026-11-07 11:20 | 17.0 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 33647 | FENGYUN 1C DEB | debris | 2026-11-08 07:17 | 16.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 32242 | FENGYUN 1C DEB | debris | 2026-11-08 08:08 | 16.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 33747 | FENGYUN 1C DEB | debris | 2026-11-08 12:55 | 16.0 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 49389 | FENGYUN 1C DEB | debris | 2026-11-08 18:05 | 15.8 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 36743 | FENGYUN 1C DEB | debris | 2026-11-08 20:43 | 15.7 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 32088 | FENGYUN 1C DEB | debris | 2026-11-09 02:37 | 15.4 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 31499 | FENGYUN 1C DEB | debris | 2026-11-09 03:23 | 15.4 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 31049 | FENGYUN 1C DEB | debris | 2026-11-09 05:39 | 15.3 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 32138 | FENGYUN 1C DEB | debris | 2026-11-09 07:51 | 15.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 37690 | FENGYUN 1C DEB | debris | 2026-11-09 20:50 | 14.7 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 33697 | FENGYUN 1C DEB | debris | 2026-11-10 02:29 | 14.4 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 36451 | COSMOS 2251 DEB | debris | 2026-11-10 02:49 | 14.4 | 3000 | cosmos-2251-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 36459 | COSMOS 2251 DEB | debris | 2026-11-10 03:18 | 14.4 | 3000 | cosmos-2251-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 35121 | FENGYUN 1C DEB | debris | 2026-11-10 07:54 | 14.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 31246 | FENGYUN 1C DEB | debris | 2026-11-10 08:16 | 14.2 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 36694 | FENGYUN 1C DEB | debris | 2026-11-10 09:47 | 14.1 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |
| 36230 | FENGYUN 1C DEB | debris | 2026-11-10 10:08 | 14.1 | 3000 | fengyun-1c-debris | yes | in the CelesTrak feed, but CelesTrak's newest element set is this same old one (> 14 d) |

72 blockers (24 block 550 km). In a fetched feed with no newer element set: 42; expected group but absent from its feed: 21; covered by no fetched group: 9.
No longer blocking: 31320, 33646, 36675, 37006, 38148
