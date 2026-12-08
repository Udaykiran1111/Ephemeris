# Real OEM files: report (2026-12-08, S5 phase 3)

What was run, on what, and what came out. Files: `testpack/real_local/` (git-ignored: NASA's public ISS
ephemeris dated 2026-12-08, eight Artemis II OEMs from April 2026, one file whose name has spaces) and
`testpack/real_local/derived/` (git-ignored, written by `tools/qa/make_oem_variants.py`). Every file went through
the real API path (`POST /plan/oem/validate` -> `POST /plan/trajectories` -> `POST /plan/screens`) of a
production-mode API on port 8020 against the **scratch** database copy (`tools/qa/run_oem_matrix.py`). Nothing
touched the live database; no network requests.

## What changed (policy)

* **Frames.** `REF_FRAME = TEME` as before, and now `EME2000` (J2000), converted to TEME. Owner decision D2 keeps
  astropy out of the API, so the runtime uses the classical IAU-76 precession + IAU-80 nutation chain in numpy
  (`backend/plan/eme2000.py`), one rotation per slice. Checked against the validated astropy transform of
  `tools/accuracy/iss_vs_nasa.py`: 1.5 m at the ISS radius, about 10 m at GEO (2026-04 to 2031); against the
  published Vallado (2006) TEME example: 1.0 m; rotation drift over 2.8 h: 0.6 m. Any other frame:
  "REF_FRAME = X; Ephemeris accepts only TEME (the SGP4 catalogue frame) or EME2000 (J2000, converted to TEME).
  ICRF, GCRF, ITRF and other frames are rejected."
* **Screening window.** A screen covers one slice: start/end inside the usable span (USEABLE times when given);
  default the first 2 hours; at most 5 h 33 min 10 s (2,000 states at 10 s, the V1 limit and time budget).
  Rule, stated in every result: file states as they are when already <= 15 s apart and <= 2,000; otherwise a
  uniform grid of at most 10 s with each state interpolated by cubic Hermite from the two file states around it.
  Never decimated silently: the statement gives the grid step, the number of file states in the window, the number
  interpolated and an error bound (h^4/384 x 3 mu^2/r^5; tested against Keplerian truth, circular and e = 0.05).
  A bound over 1 km refuses the window. The slice must stay within 100,000 km of Earth.
* **Self-exclusion.** OEM `OBJECT_ID` matched to catalogue international designators (any of `1998-067-A`,
  `1998-067A`, `1998067A`), or a NORAD id in a COMMENT. For a crewed station, its registry modules too. Result:
  "Excluded: ISS (ZARYA) (NORAD 25544) is the screened object (matched by OEM OBJECT_ID 1998-067-A). Also excluded,
  same ISS assembly (registry): ISS (UNITY) (25575), ISS (ZVEZDA) (26400), ISS (DESTINY) (26700), POISK (36086),
  ISS (NAUKA) (49044)."
* **New clear rejections.** XML ("KVN only"), an HTML page, values in metres. Lower-case keywords are read with a
  note. Covariance and acceleration columns: "accepted and ignored". Two segments: still rejected (deliberate:
  V1 screens one continuous arc).
* **Past-dated files** fail the freshness check with the existing message (every element set is dated after the
  screen time: CANNOT_SCREEN, "epoch after the screen"). Tested (`tests/test_oem_real.py`).

## Real files (API path, scratch database)

The scratch copy's ingestion is from 2026-12-06 08:30 UTC, so its status is **STALE** and every screen stops at the
existing freshness gate ("Cannot screen: the catalogue ingestion is stale ..."), unresolved 0 because the screen
never runs. That is the correct answer for that database; the screening itself is shown in the next table.

| File | Validation | Frame | Time | File states | Slice screened | Verdict | Unresolved | Time |
|---|---|---|---|---|---|---|---|---|
| `Artemis_II_OEM_2026_04_02_to_EI_v3.asc` | valid (2 COMMENT line(s) ignored.) | EME2000 | UTC | 3212 | 2026-04-02T03:07–05:07Z, 721 states (interpolated grid, step 10 s; bound 0.0 km) | CANNOT_SCREEN | 0 | 3.88 s |
| `Artemis_II_OEM_2026_04_03_to_EI.asc` | valid (2 COMMENT line(s) ignored.) | EME2000 | UTC | 3239 | 2026-04-02T01:57–03:57Z, 721 states (interpolated grid, step 10 s; bound 0.0005 km) | CANNOT_SCREEN | 0 | 3.53 s |
| `Artemis_II_OEM_2026_04_04_to_EI.asc` | valid (2 COMMENT line(s) ignored.) | EME2000 | UTC | 3235 | 2026-04-02T01:57–03:57Z, 721 states (interpolated grid, step 10 s; bound 0.0005 km) | CANNOT_SCREEN | 0 | 3.56 s |
| `Artemis_II_OEM_2026_04_06_Pre-OTC3_to_EI.asc` | rejected: The screening window reaches 324,969 km from Earth's centre; a screen covers only states within 100,000 km (nothing in the catalogue is further out).  (2 COMMENT line(s) ignored.) | — | — | — | — | — | — | 0.03 s |
| `Artemis_II_OEM_2026_04_07_Pre-Lunar-Flyby_to_EI.asc` | rejected: The screening window reaches 409,301 km from Earth's centre; a screen covers only states within 100,000 km (nothing in the catalogue is further out).  (2 COMMENT line(s) ignored.) | — | — | — | — | — | — | 0.03 s |
| `Artemis_II_OEM_2026_04_08_Post-ICPS-Sep_to_EI.asc` | valid (2 COMMENT line(s) ignored.) | EME2000 | UTC | 3259 | 2026-04-02T01:57–03:57Z, 721 states (interpolated grid, step 10 s; bound 0.0005 km) | CANNOT_SCREEN | 0 | 3.44 s |
| `Artemis_II_OEM_2026_04_09_Post-ICPS-Sep_to_EI.asc` | valid (2 COMMENT line(s) ignored.) | EME2000 | UTC | 3259 | 2026-04-02T01:57–03:57Z, 721 states (interpolated grid, step 10 s; bound 0.0005 km) | CANNOT_SCREEN | 0 | 3.54 s |
| `Artemis_II_OEM_2026_04_10_Post-ICPS-Sep-to-EI.asc` | valid (2 COMMENT line(s) ignored.) | EME2000 | UTC | 3262 | 2026-04-02T01:57–03:57Z, 721 states (interpolated grid, step 10 s; bound 0.0005 km) | CANNOT_SCREEN | 0 | 3.68 s |
| `ISS.OEM_J2K_EPH.txt` | valid (10 COMMENT line(s) ignored.) | EME2000 | UTC | 5404 | 2026-12-07T14:57–16:57Z, 721 states (interpolated grid, step 10 s; bound 0.2867 km) | CANNOT_SCREEN | 0 | 4.47 s |
| `OEM - 2026.04.02 - post-USS-2 to EI.asc` | rejected: This file is an HTML web page, not an OEM (it was probably saved from a download page instead of the file itself). Download the OEM text file and uplo | — | — | — | — | — | — | 0.0 s |

The two rejected Artemis files start beyond 300,000 km; with a window near entry interface
(`--window-start 2026-04-10T21:53:00Z --window-end 2026-04-10T23:53:00Z`) both validate and screen (CANNOT_SCREEN,
4.7 s and 4.4 s).

## The screening itself (same code, in process, ingestion gate set to OK as a labelled test override)

Scratch catalogue (element sets up to 2026-12-06), `screen_provided_trajectory` with the self-exclusion applied.

| File / window | States | Verdict | Unresolved (by reason) | Inside radius | Time |
|---|---|---|---|---|---|
| ISS, default (12-07 14:57–16:57) | 721 | CLOSE_APPROACH: THOR ABLESTAR DEB (461) 104.6 km at t+1,700 s | 12,930 (11,440 cannot bound, 1,480 radius > 300 km, 19 stale, 2 no propagation) | 1 | 7.7 s |
| ISS, 12-08 12:00–14:00 | 721 | CLOSE_APPROACH: COSMOS 2251 DEB (35071) 96.7 km | 12,936 | 1 | 8.3 s |
| ISS, 12-08 12:00–17:33 (the cap) | 2,000 | CLOSE_APPROACH: CZ-6A DEB (54611) 77.6 km | 12,937 | 3 | 14.5 s |
| Artemis 04-03, default | 721 | CANNOT_SCREEN | 23,555 (all: epoch after the screen) | 0 | 13.2 s |
| Artemis 04-06, near EI | 721 | CANNOT_SCREEN | 22,964 (all: epoch after the screen) | 0 | 12.8 s |
| ISS shifted −365 d | 721 | CANNOT_SCREEN | 13,418 (all: epoch after the screen) | 0 | 9.2 s |
| ISS shifted +3,650 d | 721 | CANNOT_SCREEN | 13,106 (all: older than 14 days) | 0 | 10.4 s |

The radius-v3 radius for these debris objects is wider than 75 km (class and element-set age), so a 78–105 km
miss is "inside the radius". This is a planning pre-check, not a conjunction assessment.

## Surprising

1. **`OEM - 2026.04.02 - post-USS-2 to EI.asc` is not an OEM**: it is an HTML web page (a saved download page).
   It used to produce 50 "data line before any META_START block" errors; it now gets one clear message.
2. **Docked visiting vehicles.** With the ISS excluded, six docked vehicles (PROGRESS-MS 34/35/36, SOYUZ-MS 29,
   CREW DRAGON 13, CYGNUS NG-25) appear as *low-confidence* approaches at 0.1 km. They do not set the verdict
   (they are unresolved: manoeuvring, position cannot be bounded) but they are listed. The brief asked for
   registry exclusion only, so they are not excluded. Owner decision: also exclude objects co-moving with the
   screened trajectory (the existing 1 km / 1 m/s co-moving rule)?
3. **Artemis `OBJECT_ID = 24`** is not an international designator, so nothing is excluded (correct; Orion is not
   in the public catalogue). Two Artemis files start more than 300,000 km out: the default window is refused with
   the 100,000 km message, a window near entry interface works.
4. **The ISS file starts a day before it was fetched** (2026-12-07 14:57 UTC) and is mostly a prediction; the
   default slice is therefore already in the past by the time of a screen on 12-08. A window from "now" is the
   useful screen.
5. **Unresolved counts are large** (about 12,900 of the in-band objects for the ISS) because radius-v3 marks
   manoeuvring/drag-affected objects as "cannot bound"; unchanged here.

## Derived-variant matrix (API path, scratch database)

Expected behaviour comes from the CCSDS OEM rules (502.0-B-3) and the stated policy above. Screens stop at the
scratch database's STALE ingestion gate (see above); the screening of the past and far-future variants is in the
in-process table.

| Variant | Expected | Actual | Result |
|---|---|---|---|
| `01_original.oem` | accept; screen (EME2000 converted) | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `02_teme.oem` | accept; screen (no conversion) | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `03_itrf.oem` | reject: REF_FRAME = ITRF; Ephemeris accepts only TEME ... or EME2000 | rejected: REF_FRAME = ITRF; Ephemeris accepts only TEME (the SGP4 catalogue frame) or EME2000 (J2000, converted to TEME). ICRF, GC | PASS |
| `04_tai.oem` | reject: TIME_SYSTEM = TAI; Ephemeris accepts only UTC | rejected: TIME_SYSTEM = TAI; Ephemeris accepts only UTC (TAI, TDB, UT1, GPS and others are rejected, not converted). | PASS |
| `04_tdb.oem` | reject: TIME_SYSTEM = TDB; Ephemeris accepts only UTC | rejected: TIME_SYSTEM = TDB; Ephemeris accepts only UTC (TAI, TDB, UT1, GPS and others are rejected, not converted). | PASS |
| `04_ut1.oem` | reject: TIME_SYSTEM = UT1; Ephemeris accepts only UTC | rejected: TIME_SYSTEM = UT1; Ephemeris accepts only UTC (TAI, TDB, UT1, GPS and others are rejected, not converted). | PASS |
| `05_moon.oem` | reject: CENTER_NAME = MOON; Ephemeris accepts only EARTH | rejected: CENTER_NAME = MOON; Ephemeris accepts only EARTH (Earth-centred states). | PASS |
| `06_two_segments_gap.oem` | reject: 2 segments found ... accepts exactly one segment | rejected: 2 segments found (META_START at lines 6, 2721); V1 accepts exactly one segment. | PASS |
| `06_two_segments_overlap.oem` | reject: 2 segments found ... accepts exactly one segment | rejected: 2 segments found (META_START at lines 6, 2721); V1 accepts exactly one segment. | PASS |
| `07_covariance.oem` | accept; note: Covariance block accepted and ignored | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `08_vers_1_0.oem` | accept | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `08_vers_3_0.oem` | accept | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `09_acceleration.oem` | accept; note: Acceleration columns accepted and ignored | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `10_bom.oem` | accept | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `10_comments_between_data.oem` | accept; note: COMMENT line(s) ignored | valid; screened (CANNOT_SCREEN, ingestion gate); note: 55 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `10_crlf.oem` | accept | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `10_lowercase_keywords.oem` | accept; note: keyword(s) in lower case were read as upper case | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `10_trailing_blanks.oem` | accept | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `11_decreasing_times.oem` | reject: earlier than the previous state | rejected: line 39: epoch 2026-12-07T16:17:18+00:00 is earlier than the previous state (times must increase). | PASS |
| `11_duplicate_times.oem` | reject: duplicate epoch | rejected: line 29: duplicate epoch 2026-12-07T15:37:18+00:00 (also on line 28). | PASS |
| `11_missing_keys.oem` | reject: Metadata is missing OBJECT_ID / TIME_SYSTEM | rejected: Metadata is missing OBJECT_ID. | PASS |
| `12_useable_narrower.oem` | accept; slice starts at USEABLE_START_TIME; states outside not used | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-08T14:57Z +2 h | PASS |
| `13_15day_4min.oem` | accept; default slice = first 2 h | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2026-12-07T14:57Z +2 h | PASS |
| `13_over_5mb.oem` | reject: the limit is 5,242,880 bytes | rejected: HTTP 413: {"detail":"File is 6,225,019 bytes; the limit is 5,242,880 bytes."} | PASS |
| `14_xml.xml` | reject: KVN only | rejected: This is a CCSDS OEM in XML form. Ephemeris reads KVN only (the plain-text form); export the OEM as KVN and upload that. | PASS |
| `15_metres.oem` | reject: the values look like metres | rejected: Positions and speeds are about 1,000 times too large: the values look like metres and m/s. OEM states must be in km and  | PASS |
| `16_far_future.oem` | accept; screen CANNOT_SCREEN (element sets older than 14 days) | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2036-12-04T14:57Z +2 h | PASS |
| `16_past.oem` | accept; screen CANNOT_SCREEN (element sets after the screen time) | valid; screened (CANNOT_SCREEN, ingestion gate); note: 1 COMMENT line(s) ignored.; slice 2025-12-07T14:57Z +2 h | PASS |

Deliberate rejections (policy, not bugs): other frames (ITRF), time systems (TAI, TDB, UT1) and centres (MOON),
two segments (gap or overlap), XML, metres, files over 5 MB, missing keys, duplicate or decreasing times.
Bugs found and fixed (with tests): the HTML page was reported as 50 unrelated errors; lower-case keywords were
reported as "data line before any META_START block".
