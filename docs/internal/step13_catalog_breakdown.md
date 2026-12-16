# Catalogue breakdown (2026-11-25 16:40 UTC, read-only)

Total entities: **71,294**. Buckets are exclusive and sum to the total. "Usable" = newest non-quarantined element set propagates with SGP4 to the report time without error.

| Bucket | Count | Share |
|---|---:|---:|
| decayed | 35,826 | 50.3% |
| in_orbit_usable | 19,647 | 27.6% |
| in_orbit_not_usable | 15,821 | 22.2% |


Produced by `python -m backend.catalog_breakdown` (read-only transaction, no network). The tables and
examples below are the script's output, unedited.

## Reading it
- **71,294, not 71,293.** The entity count is one higher than the figure in the request; no rows were added
  by this step (read-only). Ingestion adds entities when a fetched element set names a new object.
- **Every in-orbit object that has an element set is usable.** All 19,647 propagate with SGP4 to the report
  time without error; no in-orbit object has only quarantined element sets (there is one quarantined set
  in the whole database). So "stale TLEs that fail SGP4" is **0** today; staleness shows up as age instead:
  17,860 current (<= 3 d), 1,670 at 3-14 d, 117 older than 14 d (these block screening under the 14-day rule).
- **The 15,821 in-orbit objects without elements have never had one.** They are SATCAT entries for which
  we hold no element set at all. Reasons, first match wins:

| Reason | Count | Evidence | Confidence |
|---|---:|---|---|
| Not in any CelesTrak group we fetch | 14,854 | object type / status; Ephemeris fetches `active` + a few supplementary groups, never the full catalogue | Structural, certain for the "why we have none". Whether CelesTrak publishes elements for each one is **unknown** without a SATCAT status or GP fetch. Mostly debris (about 9,700) and rocket bodies (about 2,400), then payloads without an active status, e.g. Vanguard 1, which certainly has public elements. |
| US "USA <n>" payload | 592 | name + owner | Heuristic: the US does not publish these orbits. |
| NORAD above 99,999 | 201 | catalogue number | Certain: beyond the 5-digit TLE field (OMM only), and not in our groups. (1,075 such objects do have OMM elements from `active`.) |
| SATCAT: not in Earth orbit (Sun, Moon, Venus, Mars, landed/impacted) but no decay date | 112 | October 2026 SATCAT cache | Certain where covered, **lower bound**: the cache covers NORAD 1-13,350 only. |
| SATCAT data status NEA / NIE / NCE ("lost" = NCE) | 62 | October 2026 SATCAT cache | Same: lower bound, NORAD 1-13,350 only. |
| Launched in the last 60 days | 0 | launch date | All recent launches have NORAD > 99,999 and fall in the row above. |

- **Why "lost" and "beyond the limits" are not fully counted:** CelesTrak's SATCAT has `DATA_STATUS_CODE`,
  `ORBIT_CENTER` and `ORBIT_TYPE`, but our loader stores only the decay date (Step 8c-2 scope), and the raw
  CSV from that fetch was not kept. To classify all 14,854 "outside our feeds" objects properly would take
  one more SATCAT request (the same approved single fetch), keeping those three columns in
  `satcat_staging`. Not done; needs your approval.
- **281 decayed objects still have element sets** (decay date set after we ingested them, e.g. SWIFT,
  decayed 2026-11-04). They are excluded from screening by the decay rule.

## decayed (35,826)

| Sub-bucket | Count | Meaning |
|---|---:|---|
| no element sets | 35,545 |  |
| with element sets | 281 |  |

Examples — decayed / no element sets:

- 1 SL-1 R/B (rocket_body, launched 1957-10-04) — decay date 1957-12-01
- 2 SPUTNIK 1 (payload, launched 1957-10-04) — decay date 1958-01-03
- 3 SPUTNIK 2 (payload, launched 1957-11-03) — decay date 1958-04-14
- 4 EXPLORER 1 (payload, launched 1958-02-01) — decay date 1970-03-31
- 6 EXPLORER 3 (payload, launched 1958-03-26) — decay date 1958-06-28

Examples — decayed / with element sets:

- 26410 CLUSTER II-FM7 (SAMBA) (payload, launched 2000-07-16) — decay date 2026-08-31
- 26464 CLUSTER II-FM8 (TANGO) (payload, launched 2000-08-09) — decay date 2026-09-01
- 26702 ODIN (payload, launched 2001-02-20) — decay date 2026-08-03
- 28485 SWIFT (payload, launched 2004-11-20) — decay date 2026-11-04
- 30597 FENGYUN 1C DEB (debris, launched 1999-05-10) — decay date 2026-08-13

## in_orbit_usable (19,647)

| Sub-bucket | Count | Meaning |
|---|---:|---|
| current (<= 3 d) | 17,856 |  |
| 3-14 d | 1,674 |  |
| > 14 d | 117 |  |

Examples — in_orbit_usable / current (<= 3 d):

- 900 CALSPHERE 1 (payload, launched 1964-10-06) — epoch 2026-11-24, age 0.9 d, alt 967 km
- 902 CALSPHERE 2 (payload, launched 1964-10-06) — epoch 2026-11-24, age 0.9 d, alt 1,068 km
- 1361 LCS 1 (payload, launched 1965-05-06) — epoch 2026-11-24, age 0.9 d, alt 2,794 km
- 1512 TEMPSAT 1 (payload, launched 1965-08-13) — epoch 2026-11-24, age 1.1 d, alt 1,081 km
- 1520 CALSPHERE 4A (payload, launched 1965-08-13) — epoch 2026-11-24, age 0.8 d, alt 1,174 km

Examples — in_orbit_usable / 3-14 d:

- 25159 ORBCOMM FM04 (payload, launched 1998-02-10) — epoch 2026-11-22, age 3.3 d, alt 747 km
- 27640 CORIOLIS (payload, launched 2003-01-06) — epoch 2026-11-22, age 3.7 d, alt 839 km
- 28361 NAVSTAR 55 (USA 178) (payload, launched 2004-06-23) — epoch 2026-11-15, age 10.1 d, alt 19,994 km
- 28372 APRIZESAT 1 (payload, launched 2004-06-29) — epoch 2026-11-21, age 3.7 d, alt 717 km
- 28413 SHIJIAN-6 01A (SJ-6 01A) (payload, launched 2004-09-08) — epoch 2026-11-22, age 3.6 d, alt 505 km

Examples — in_orbit_usable / > 14 d:

- 20776 SKYNET 4C (payload, launched 1990-08-30) — epoch 2026-08-14, age 103.6 d, alt 36,267 km
- 25867 CXO (payload, launched 1999-07-23) — epoch 2026-10-20, age 36.0 d, alt 129,615 km
- 26356 USA 149 (DSP 20) (payload, launched 2000-05-08) — epoch 2026-10-18, age 37.7 d, alt 36,152 km
- 28885 SYRACUSE 3A (payload, launched 2005-10-13) — epoch 2026-10-19, age 37.4 d, alt 36,230 km
- 29643 WILDBLUE-1 (payload, launched 2006-12-08) — epoch 2026-10-19, age 37.3 d, alt 36,107 km

## in_orbit_not_usable (15,821)

| Sub-bucket | Count | Meaning |
|---|---:|---|
| no_elements:outside_ingested_feeds | 14,854 | not in any CelesTrak group Ephemeris has fetched (only 'active' plus a few supplementary groups; the full catalogue is never fetched) |
| no_elements:us_classified_pattern | 592 | US 'USA <n>' payload: orbits of these are not published (name/owner heuristic) |
| no_elements:norad_above_tle_limit | 201 | catalogue number above 99,999 (beyond the 5-digit TLE field; published only as OMM, and not in any group we fetch) |
| no_elements:not_earth_orbit | 112 | SATCAT says it is not in Earth orbit (orbits the Sun, Moon or another body, or landed/impacted there) but it has no decay date |
| no_elements:satcat_no_elements | 62 | SATCAT data status says no public elements (NEA no elements available, NIE no initial elements, NCE no current elements = lost) |

Examples — in_orbit_not_usable / no_elements:outside_ingested_feeds:

- 5 VANGUARD 1 (payload, launched 1958-03-17) — payload, ops status ''
- 11 VANGUARD 2 (payload, launched 1959-02-17) — payload, ops status ''
- 12 VANGUARD R/B (rocket_body, launched 1959-02-17) — rocket_body, ops status ''
- 16 VANGUARD R/B (rocket_body, launched 1958-03-17) — rocket_body, ops status ''
- 20 VANGUARD 3 (payload, launched 1959-09-18) — payload, ops status ''

Examples — in_orbit_not_usable / no_elements:us_classified_pattern:

- 15071 USA 3 (payload, launched 1984-06-25) — name USA 3, owner US
- 15226 USA 4 (payload, launched 1984-08-28) — name USA 4, owner US
- 15423 USA 6 (payload, launched 1984-12-04) — name USA 6, owner US
- 15453 USA 7 (DSP 12) (payload, launched 1984-12-22) — name USA 7 (DSP 12), owner US
- 15543 USA 8 (payload, launched 1985-01-24) — name USA 8, owner US

Examples — in_orbit_not_usable / no_elements:norad_above_tle_limit:

- 100099 BLOCK DM-SL DEB (debris, launched 2026-02-12) — NORAD 100099
- 100138 YINLI-1 R/B (rocket_body, launched 2026-07-22) — NORAD 100138
- 100141 CZ-3B R/B (rocket_body, launched 2026-07-23) — NORAD 100141
- 100173 CZ-7A R/B (rocket_body, launched 2026-07-29) — NORAD 100173
- 100175 CZ-6A DEB (debris, launched 2026-07-30) — NORAD 100175

Examples — in_orbit_not_usable / no_elements:not_earth_orbit:

- 27 PIONEER 5 (payload, launched 1960-03-11) — SATCAT cache: ORBIT_CENTER=SU, ORBIT_TYPE=ORB
- 80 VENERA 1 (payload, launched 1961-02-12) — SATCAT cache: ORBIT_CENTER=SU, ORBIT_TYPE=ORB
- 112 LUNA 1 (payload, launched 1959-01-02) — SATCAT cache: ORBIT_CENTER=SU, ORBIT_TYPE=ORB
- 113 PIONEER 4 (payload, launched 1959-03-03) — SATCAT cache: ORBIT_CENTER=SU, ORBIT_TYPE=ORB
- 221 RANGER 3 (payload, launched 1962-01-26) — SATCAT cache: ORBIT_CENTER=SU, ORBIT_TYPE=ORB

Examples — in_orbit_not_usable / no_elements:satcat_no_elements:

- 3889 OPS 3148 (payload, launched 1969-04-13) — SATCAT cache: DATA_STATUS_CODE=NEA
- 4418 OPS 5346 (payload, launched 1970-06-19) — SATCAT cache: DATA_STATUS_CODE=NEA
- 4493 SKYNET 1B (payload, launched 1970-08-19) — SATCAT cache: DATA_STATUS_CODE=NEA
- 5053 OPS 4788 (payload, launched 1971-03-21) — SATCAT cache: DATA_STATUS_CODE=NEA
- 5205 TITAN 3C TRANSTAGE R/B (rocket_body, launched 1971-05-05) — SATCAT cache: DATA_STATUS_CODE=NEA
