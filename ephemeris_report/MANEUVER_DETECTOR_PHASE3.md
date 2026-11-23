# EPHEMERIS — Phase 3: Offline Validation Foundation

**Objective:** create reproducible, independently checkable regression cases for the existing inclination-change-rate heuristic without changing production behavior.  
**Scope:** offline fixture/test assets plus read-only historical-record recovery. This is not scientific validation and does not assign physical-maneuver labels.  
**Production code, database, schema, migrations, configuration, `.env`, ingestion, background jobs, Docker resources, and existing audits changed:** **none**.

## Executive result

The requested offline foundation now exists. It freezes nine recoverable historical TLE pairs (C1–C8 and C10) with history IDs, raw TLE lines, epochs, CelesTrak source/fetch metadata where stored, expected full-precision inclination-rate calculations, and associated alert IDs where applicable. It preserves C9 as an explicit non-recoverable provenance exception.

The fixture is internally reproducible: six dependency-free offline tests passed, including exact rate recomputation, TLE checksums, pair-level deduplication, missing-provenance handling, inclusive threshold behavior, and a guard against treating any fixture as ground truth.

This does **not** recover the detector's exact historical runtime input pairs. The detector selected the two newest qualifying TLE rows dynamically but did not persist either row ID. The frozen pairs are retrospective reconstructions that match persisted `curr_epoch`/trigger values where alerts exist; they are not proof of which rows the scheduled process selected at that earlier time. All cases remain `unknown` because no independently citable source was found that ties a physical maneuver or non-maneuver to the specific object and time window.

## 1. Read-only recovery method and database safety

The actual schema was inspected. `tle_history` contains `id`, `entity_id`, `epoch`, raw `line1`/`line2`, derived elements, `source`, `fetched_at`, and `raw_payload`. `alerts` contains only alert-level fields and JSON detail; it has no previous/current `tle_history` foreign keys. This is the decisive provenance limitation.

Two successful database snapshots used an explicit transaction equivalent to:

```sql
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
-- targeted SELECTs only
ROLLBACK;
```

| Snapshot UTC | Result | Isolation / read-only | State changed |
|---|---|---|---|
| 2026-10-17 21:55:38.014744 | C1, C2, C5–C8, C9 alert/provenance lookup | `repeatable read` / `on` | No |
| 2026-10-17 22:02:34.433896 | C3, C4, C10 history lookup | `repeatable read` / `on` | No |

Two failed read-only query attempts were also rolled back:

- a local JSON serializer encountered a circular reference after the C1/C2/C5–C8/C9 SELECTs completed but before emitting output;
- `asyncpg` rejected ISO strings passed to a `timestamptz[]` parameter for the C3/C4/C10 query.

Both were client-side reporting/parameter errors. Neither wrote database state. The corrected transactions above completed.

### Pair-recovery rule

For an alert with `detail.curr_epoch`, recovery matched the current TLE by `(entity_id, curr_epoch)` and selected the latest same-entity row strictly earlier than `curr_epoch - 1 hour`. That reproduces the Phase 1B constraint-aware reconstruction and avoids post-hoc nearly adjacent rows.

It is still an approximation because the production query used the two newest history rows at the detector's processing time; a later history snapshot cannot prove its prior row selection. C10 is a deliberately selected non-alert ISS history comparison, not detector input provenance. C9 has no `curr_epoch` and cannot yield even an approximate pair.

## 2. Recovery determination for C1–C10

| Case | Recovery outcome | Frozen pair/history IDs | Verified relationship | Scientific label |
|---|---|---|---|---|
| C1 STARLINK-34278 (64391) | Retrospective pair recovered | `190361 -> 205334` | Current epoch and calculated rate exactly match alert 392348 trigger | `unknown` |
| C2 STARLINK-35643 (66456) | Retrospective pair recovered | `206645 -> 220949` | Current epoch and calculated rate exactly match alert 392480 trigger | `unknown` |
| C3 GAOFEN-13 01 (46610) | Retrospective pair recovered | `512544 -> 536778` | Current epoch and calculated rate exactly match alert 409639 trigger | `unknown` |
| C4 KUIPER-00590 (69276) | Retrospective pair recovered | `185531 -> 198117` | Current epoch and calculated rate exactly match alert 392168 trigger | `unknown` |
| C5 ECHOSTAR 14 (36499) | Retrospective pair recovered | `467928 -> 480174` | Same pair is linked by current epoch/rate to alerts 403325 and 403429 | `unknown` |
| C6 ECHOSTAR 15 (36792) | Retrospective pair recovered | `467939 -> 480184` | Same pair is linked by current epoch/rate to alerts 403326 and 403430 | `unknown` |
| C7 GALAXY 31 (54243) | Retrospective pair recovered | `469557 -> 481688` | Same pair is linked by current epoch/rate to alerts 403351 and 403447 | `unknown` |
| C8 HORN-R (69507) | Retrospective pair recovered | `457762 -> 471992` | Same pair is linked by current epoch/rate to alerts 403205 and 403481 | `unknown` |
| C9 IMAGE (26113) | **Not recoverable** | None | Alert 396850 only stores `{"note":"Deduplication test maneuver"}`; no `curr_epoch` or history IDs | `unknown` |
| C10 ISS (25544) | Exact history pair recovered for offline control | `639702 -> 675869` | Non-alert selected comparison; it is not a detector input/event label | `unknown` |

“Exactly match” above means numerical equality of the current frozen calculation and persisted alert trigger to the precision stored in the database snapshot. It does **not** mean exact original runtime input-pair provenance.

### Recovered expected calculations

| Case | Elapsed seconds | Delta inclination (deg) | Expected rate (deg/day) | Threshold outcome at 0.1 |
|---|---:|---:|---:|---|
| C1 | 5,649.410033 | +0.006700000000002149 | 0.10246733669865765 | triggers |
| C2 | 5,653.264288 | -0.026499999999998636 | 0.4050049464094473 | triggers |
| C3 | 86,225.686240 | -0.1978 | 0.19819987227972913 | triggers |
| C4 | 28,799.999691 | +0.1016000000000048 | 0.3048000032702644 | triggers |
| C5 | 9,892.689411 | -0.0167 | 0.1458531588382443 | triggers |
| C6 | 20,434.267880 | +0.040900000000000006 | 0.1729330368355727 | triggers |
| C7 | 20,447.096537 | +0.024999999999999998 | 0.1056384702880126 | triggers |
| C8 | 5,715.825686 | +0.009900000000005682 | 0.14964767069374604 | triggers |
| C10 | 61,321.142868 | +0.0006000000000057071 | 0.0008453854180681214 | does not trigger |

C5–C8 contain eight alert rows but only four unique pair keys. Each pair is therefore one offline evaluation event, not two independent observations.

## 3. Offline fixture and test assets

| File | Purpose |
|---|---|
| `arectretrue/phase3_offline/maneuver_pair_fixtures.json` | Frozen input rows and expected calculations for C1–C8/C10 plus C9's explicit non-recoverable alert record |
| `arectretrue/phase3_offline/offline_validation.py` | Dependency-free implementation of the documented rate formula, inclusive threshold comparison, pair-level grouping, provenance guard, and TLE checksum check |
| `arectretrue/phase3_offline/test_offline_validation.py` | Standard-library `unittest` suite over the frozen fixture |

Fixture SHA-256 at creation:

```text
B3BD1CCFBEDAA514BA24B28EED7C21142A52D46D7F5FFDB6C0F903F66F98B7A4
```

The fixture includes immutable copies of the raw TLE lines used for every recovered pair, rather than relying on future database history retention. Each recovered row records its database `tle_history` ID, entity/NORAD IDs, epoch, CelesTrak source, `fetched_at`, inclination, and—where recovered for the wider cases—context elements. The exact original database snapshot is not immutable at the database level; the fixture preserves the selected raw rows as the offline evidence artifact.

### Tests actually run

`pytest` is not installed in the existing virtual environment (`No module named pytest`), despite the repository containing several ad hoc test-named files. No package was installed. The smallest dependency-free test setup is therefore the Python standard library runner:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s arectretrue\phase3_offline -p 'test_*.py' -v
```

Actual result: **6 tests passed**.

1. Full-precision recomputation of every frozen rate and match to linked alert triggers.
2. Standard TLE checksum validation for all 18 frozen TLE lines.
3. Inclusive boundary behavior (`rate >= 0.1`).
4. Pair-level grouping: eight repeated C5–C8 alert rows collapse to four event keys.
5. C9 cannot be silently reconstructed without provenance.
6. All fixture cases remain `unknown`; no fixture is allowed to become ground truth through test metadata.

The tests check arithmetic and provenance handling, not orbital-mechanics truth or real-world maneuver occurrence.

## 4. Independent-evidence search

Searched public web sources on 2026-10-18 for the exact objects/NORAD IDs and August 2026 windows, including:

```text
NORAD 64391 STARLINK-34278 maneuver August 2026
NORAD 66456 STARLINK-35643 maneuver August 2026
NORAD 36499 ECHOSTAR 14 maneuver August 2026
NORAD 36792 ECHOSTAR 15 maneuver August 2026
NORAD 54243 GALAXY 31 maneuver August 2026
NORAD 69507 HORN-R maneuver August 2026
NORAD 26113 IMAGE satellite maneuver August 2026
```

No operator, agency, or other independently citable source was found that identifies a maneuver/non-maneuver event for any fixture object in its corresponding TLE-pair interval. Public catalogue pages do corroborate identities/regime context—for example, [CelesTrak's GEO table](https://celestrak.org/Norad/elements/table-geo.php?FORMAT=json) includes ECHOSTAR 14, ECHOSTAR 15, and GALAXY 31, while [CelesTrak's active catalogue](https://celestrak.org/norad/elements/table.php?FORMAT=csv&GROUP=active&OLDEST=&SHOW-OPS=) identifies HORN-R—but they are catalogue/TLE sources, not independent event labels.

Likewise, the repository's RAG narratives, the detector's alert rows, the same TLE deltas, and object names were not used as labels. A lack of public search hits is not evidence that no maneuver occurred; it means the correct classification is `unknown`.

## 5. Verified results versus assumptions

### Verified

- The inspected schema stores enough raw historical data to freeze retrospective C1–C8 and C10 pairs.
- All frozen TLE lines passed the standard checksum test.
- The frozen arithmetic reproduces the persisted triggers for C1–C8 at the stored precision.
- C5–C8 each represent one duplicate pair with two persisted alerts.
- C9 lacks sufficient stored pair provenance.
- The offline test suite passed without production imports, a database connection, or network access.

### Not verified / not assumed

- That any recovered pair is the precise pair used by the scheduled detector at its original processing time.
- That any rate excursion corresponds to a physical maneuver, station keeping, reboost, collision avoidance, fit variation, or any other cause.
- That C10 is a non-maneuver; it is only a selected non-alert history pair.
- Any precision, recall, false-positive rate, threshold validity, or scientifically validated orbit-regime behavior.
- Any conclusion from the source-code comment that 0.1 deg/day implies propulsion.

## 6. Limitations and next decision

This phase solves offline reproducibility for a small case set, not scientific attribution. The principal unresolved constraints are:

1. Existing alerts did not persist both TLE history IDs; production-time provenance cannot be reconstructed exactly.
2. All available candidate cases lack independently sourced event labels tied to object/time windows.
3. The fixture is intentionally too small and non-random to estimate performance.
4. Two-point TLE-element rates remain vulnerable to cadence, source, fitting, age, and orbit-regime effects described in Phase 2.

**Next decision:** approve a governed acquisition and adjudication plan for independent event evidence before any threshold change. In parallel, design—but do not yet deploy—production provenance capture for both TLE IDs, raw-input hashes, detector/configuration version, and processing run ID. Only after those inputs and grouped holdout labels exist should the threshold be retained, revised, or replaced on performance evidence.

## Exact files created or modified

Created:

- `arectretrue/phase3_offline/maneuver_pair_fixtures.json`
- `arectretrue/phase3_offline/offline_validation.py`
- `arectretrue/phase3_offline/test_offline_validation.py`
- `arectretrue/MANEUVER_DETECTOR_PHASE3.md`

Modified existing application/schema/configuration/audit files: **none**.
