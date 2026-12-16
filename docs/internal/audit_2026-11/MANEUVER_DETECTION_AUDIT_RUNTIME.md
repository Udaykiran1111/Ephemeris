# EPHEMERIS — Maneuver Detection Audit, Phase 1B: Runtime Evidence

**Audit scope:** current production-like database evidence only. This report supplements and preserves `MANEUVER_DETECTION_AUDIT.md`; it does not repeat that report's static-code analysis and makes no application changes.

**Snapshot:** 2026-10-17 21:40:27.423191 UTC (database `clock_timestamp()` inside the successful transaction).  
**State changed:** **No.** All successful database reads ran in an explicit `REPEATABLE READ`, `READ ONLY` transaction and ended with `ROLLBACK`. No backend, ingestion task, background job, migration, seed operation, script under `tmp/`, Docker resource, database record, or configuration was started or changed.

## Executive result

The previously blocked runtime audit is now complete against the existing database. At the snapshot there were **75 open `maneuver_detected` alerts** for **65 unique objects**, spanning 2026-08-03 through 2026-10-14.

For 74 of 75 alerts, an approximate, constraint-aware reconstruction found an eligible preceding TLE and recalculated the persisted inclination-change trigger **exactly** (within `1e-10 deg/day`). This confirms internal numerical consistency between the persisted trigger and the reconstructed orbital-element pair; it does **not** establish that the alert is a physical maneuver.

One alert cannot be reconstructed from database provenance. Its stored detail lacks the detector's `curr_epoch` field, so neither input TLE can be identified from the alert alone. Four exact reconstructed TLE-pair combinations each produced two alerts roughly ten days apart, demonstrating repeated alerting for the same historical comparison after the seven-day cooldown elapsed.

**Decision:** **NO-GO for asserting scientific detection quality.** The runtime evidence supports proceeding to the planned coordinate-frame and independent orbital-mechanics validation phase, but not claims of precision, recall, false-positive rate, or maneuver truth without independent labelled ground truth.

## Why the earlier runtime attempt differed

The earlier audit process was running in a sandboxed execution context. Its Docker Desktop named-pipe access failed with a Docker API permission error, and its TCP check found port 5435 closed. A host-level, read-only check in the user's normal Windows execution context found Docker Desktop available and the existing database container running:

```text
Docker Desktop: 4.85.0
Docker Engine: 29.6.2
Container: ephemeris1-db
Image: postgis/postgis:16-3.4
State: Up
Published port: 0.0.0.0:5435 -> 5432/tcp
```

The difference is therefore an execution-boundary/permissions issue for the sandboxed audit process, not evidence that Docker or PostgreSQL was unavailable. No Docker resource was started, stopped, recreated, or altered during this audit.

## Read-only method and executed queries

The audit loaded the application's normal connection settings without printing the connection URL or secrets, opened an `asyncpg` connection, then executed the equivalent of:

```sql
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SHOW transaction_isolation; -- repeatable read
SHOW transaction_read_only; -- on
SELECT clock_timestamp();
-- read-only SELECT/CTE queries described below
ROLLBACK;
```

The successful transaction verified PostgreSQL **16.4**, isolation **repeatable read**, and `transaction_read_only = on` before reading data.

Query groups executed:

1. Counted `alerts` where `alert_type = 'maneuver_detected'`; grouped their status, date bounds, and distinct entities.
2. Joined alerts to `entities` for object names/NORAD IDs and grouped repeated alerted objects.
3. Reconstructed candidate TLE pairs using the alert's persisted `detail.curr_epoch`, matching it to the entity's current TLE and selecting the latest historical TLE strictly earlier than `curr_epoch - interval '1 hour'`.
4. Calculated pair gap, raw orbital-element deltas, and `abs(delta inclination) / elapsed days`; compared that value with persisted `detail.change_rate_deg_day`.
5. Aggregated reconstruction completeness, gap/rate percentiles, small-delta counts, and exact reconstructed-pair duplicates.
6. Queried the ISS (`NORAD 25544`) TLE history for representative current comparisons.

This reconstruction is explicitly **approximate**. The detector did not store the previous TLE ID/epoch, current TLE ID, or an immutable alert-to-input-pair link. The one-hour eligibility constraint recreates the detector's documented condition and avoids choosing a later, nearly identical history row, but it cannot prove which rows were in memory when the detector ran.

### Query failure recorded

One initial focused follow-up SELECT failed with PostgreSQL `UndefinedColumnError` because an outer query referenced `cur_epoch` without its table alias. The transaction's `finally` block rolled it back and closed the connection. The corrected, qualified query then completed successfully in a new read-only transaction. No state was changed by either attempt.

## Current alert population

| Measure | Result |
|---|---:|
| `maneuver_detected` alerts | 75 |
| Status: `open` | 75 |
| Other statuses | 0 |
| Unique alerted objects | 65 |
| Earliest alert `created_at` | 2026-08-03 05:42:22.421012 UTC |
| Latest alert `created_at` | 2026-10-14 17:10:09.920722 UTC |

`created_at` is alert-processing time, not an observation epoch; pair epochs below are the meaningful orbital-observation times.

## Reconstruction coverage and observation gaps

| Reconstruction outcome | Alerts | Share of all 75 |
|---|---:|---:|
| Persisted `curr_epoch` present | 74 | 98.7% |
| Current TLE matched from `curr_epoch` | 74 | 98.7% |
| Eligible prior TLE reconstructed | 74 | 98.7% |
| Valid inclination pair/rate | 74 | 98.7% |
| Missing `curr_epoch`, so no pair can be reconstructed | 1 | 1.3% |
| Missing current TLE after `curr_epoch` lookup | 0 | 0.0% |
| Missing eligible prior TLE | 0 | 0.0% |
| Reconstructed pair failing the one-hour gap condition | 0 | 0.0% |
| Missing inclination among reconstructed pairs | 0 | 0.0% |

The missing-data denominator for rate evaluation is therefore **1 / 75**, not zero. It must remain visible in future reporting rather than silently excluding the record.

### Gap and rate distributions for the 74 valid approximate pairs

| Measure | Result |
|---|---:|
| Gap >1 and <12 hours | 72 (97.3%) |
| Gap 12–24 hours | 2 (2.7%) |
| Gap >=24 hours | 0 |
| Minimum / maximum gap | 1.5632 h / 23.9516 h |
| Gap p10 / p50 / p90 / p99 | 1.5693 / 3.4256 / 8.0004 / 18.2451 h |
| Rate p10 / p50 / p90 / p99 | 0.10525 / 0.13804 / 0.28465 / 0.39318 deg/day |
| Raw absolute inclination change <0.01 deg | 10 (13.5%) |

The predominance of short comparisons means small element differences can cross the daily-rate threshold when divided by only a few hours. It is an operational sensitivity finding, not proof of erroneous alerts.

## Persisted trigger versus reconstructed rate

For every comparable alert, the recalculation used:

```text
abs(current inclination - prior inclination) / (pair gap in seconds / 86,400)
```

| Comparison | Result |
|---|---:|
| Comparable alerts | 74 |
| Exact within `1e-10 deg/day` | 74 |
| Different | 0 |
| Largest absolute difference | 0.0 deg/day |

This is strong evidence that the 74 alert payloads are numerically consistent with the reconstructed inclination-rate rule. It does not validate the element source, frame interpretation, sampling strategy, physical attribution, or alert usefulness.

## Representative reconstructed cases

All cases below were `open` at the snapshot. TLE IDs and predecessor selection are approximate as described above.

| Selection | Object | Alert created UTC | Pair epochs UTC (prior -> current) | Gap | Inclination prior -> current | Raw delta i | Persisted / recalculated rate |
|---|---|---|---|---:|---|---:|---:|
| Short gap; small nonzero delta | STARLINK-34278 (64391) | 2026-08-03 18:54:27.601469 | 2026-08-02 21:56:34.315566 -> 2026-08-02 23:30:43.725599 | 1.5693 h | 42.9959 -> 43.0026 deg | +0.0067 deg | 0.10246734 / 0.10246734 deg/day |
| Short gap; large raw delta | KUIPER-00590 (69276) | 2026-08-03 05:42:23 | 2026-08-02 14:00:01.999882 -> 2026-08-02 22:00:01.999573 | 8.0000 h | 51.9002 -> 52.0018 deg | +0.1016 deg | 0.30480000 / 0.30480000 deg/day |
| Longest observed gap | GAOFEN-13 01 (46610) | 2026-08-28 | 2026-08-26 23:51:35.234804 -> 2026-08-27 23:48:40.921044 | 23.9516 h | 0.2820 -> 0.0842 deg | -0.1978 deg | 0.19819987 / 0.19819987 deg/day |
| Largest rate | STARLINK-35643 (66456) | 2026-08-04 | 2026-08-03 07:00:46.759982 -> 2026-08-03 08:35:00.024270 | 1.5704 h | 42.9998 -> 42.9733 deg | -0.0265 deg | 0.40500495 / 0.40500495 deg/day |

Additional raw element changes for these same pairs:

| Object | Delta eccentricity | Delta mean motion (rev/day) | Delta perigee (km) | Delta apogee (km) |
|---|---:|---:|---:|---:|
| STARLINK-34278 | +0.0000866 | -0.00009805 | -0.5648 | +0.6235 |
| KUIPER-00590 | -0.0000101 | -0.00158121 | +0.5694 | +0.4280 |
| GAOFEN-13 01 | +0.0005610 | +0.00005633 | -25.2246 | +22.0664 |
| STARLINK-35643 | +0.0005639 | -0.00079938 | -3.6298 | +4.1085 |

The maneuver rule itself only used inclination rate. The additional elements are reported as context and were not retrospectively treated as detector inputs.

## Alert provenance exception

The sole non-reconstructable row is:

| Alert ID | Object | Created UTC | Persisted trigger | Stored detail |
|---:|---|---|---:|---|
| 396850 | IMAGE (NORAD 26113) | 2026-08-14 11:18:39.857926 | 0.25 deg/day | `{ "note": "Deduplication test maneuver" }` |

It has no `curr_epoch`, current TLE, prior TLE, or pair rate that can be recovered using the detector's expected payload convention. The database alone cannot establish its insertion path; it should be classified as a **data-provenance exception**, not silently included in detection-rate statistics.

## Duplicate and repeated-alert evidence

Nine objects had more than one maneuver alert: one had three and eight had two. That is **19 alerts across 9 objects**, or 10 alerts beyond one per affected object.

| Object | NORAD | Alert count | Alert-created range UTC |
|---|---:|---:|---|
| OPTUS 10 | 40146 | 3 | 2026-08-03 to 2026-09-16 |
| TELSTAR 11N | 34111 | 2 | 2026-08-15 to 2026-08-26 |
| JCSAT 12 | 35755 | 2 | 2026-08-15 to 2026-08-26 |
| ECHOSTAR 14 | 36499 | 2 | 2026-08-16 to 2026-08-26 |
| ECHOSTAR 15 | 36792 | 2 | 2026-08-16 to 2026-08-26 |
| SES-15 | 42709 | 2 | 2026-08-15 to 2026-08-26 |
| GALAXY 31 | 54243 | 2 | 2026-08-16 to 2026-08-26 |
| KUIPER-00502 | 68883 | 2 | 2026-08-03 to 2026-08-10 |
| HORN-R | 69507 | 2 | 2026-08-16 to 2026-08-26 |

Four reconstructed **identical current/prior TLE-ID pairs** each generated two alerts:

| Object | Current / prior TLE IDs | Alert timestamps UTC |
|---|---|---|
| ECHOSTAR 14 (36499) | 480174 / 467928 | 2026-08-16 18:57:41.809602; 2026-08-26 19:24:42.883382 |
| ECHOSTAR 15 (36792) | 480184 / 467939 | 2026-08-16 18:57:41.809602; 2026-08-26 19:24:42.883382 |
| GALAXY 31 (54243) | 481688 / 469557 | 2026-08-16; 2026-08-26 |
| HORN-R (69507) | 471992 / 457762 | 2026-08-16; 2026-08-26 |

The approximately ten-day separations are consistent with an alert cooldown expiring and the detector re-evaluating unchanged historical TLEs. They are not independent evidence of four additional physical events.

## ISS history inspection

ISS is NORAD 25544. The following are current historical TLE comparisons, inspected as a control/example of ordinary history; they are not asserted to be maneuver alerts or ground truth.

| Prior -> current epochs UTC | Gap | Delta i | Recalculated inclination rate | Delta eccentricity | Delta mean motion (rev/day) | Delta perigee / apogee (km) |
|---|---:|---:|---:|---:|---:|---:|
| 2026-10-13 02:41:20.970544 -> 2026-10-13 19:43:22.113412 | 17.0337 h | +0.0006 deg | 0.000845 deg/day | -0.0000014 | +0.00009041 | -0.0169 / -0.0360 |
| 2026-09-18 -> 2026-10-13 | 583.7797 h | +0.0011 deg | 0.000045 deg/day | +0.0001897 | -0.00321345 | -0.3499 / +2.2302 |
| 2026-09-17 -> 2026-09-18 | 38.7051 h | 0.0000 deg | 0.000000 deg/day | (history inspected) | (history inspected) | (history inspected) |

The selected ISS comparisons are well below the 0.1 deg/day inclination threshold. This limited history inspection is not an absence-of-maneuvers conclusion and does not replace independent validated maneuver history.

## Runtime findings and next phase boundary

1. **Provenance is insufficient for exact reproduction.** Persisting only `curr_epoch` allowed a close reconstruction for 74 rows, but it cannot identify the actual previous input row. One row lacks even that field. Future scientific validation needs immutable input TLE IDs/epochs, calculator version, configuration snapshot, and a precise run timestamp.
2. **The calculation is self-consistent, not independently validated.** Exact agreement for 74 reconstructed pairs validates data-path arithmetic only. It cannot resolve the static audit's coordinate-frame and orbital-mechanics concerns.
3. **Repeated alerting is observed.** Four exact reconstructed pairs repeated after approximately ten days. The existing cooldown is not a durable pair-level deduplication key.
4. **Short gaps dominate.** 72 of 74 reconstructed observations are under 12 hours and 10 have raw inclination movement under 0.01 degrees. The threshold is particularly sensitive to sampling cadence.
5. **No performance claim is supportable.** This audit has no independent labelled maneuver/non-maneuver truth set. It therefore reports neither precision, recall, nor false-positive rate.

The proper next step is the user-specified independent coordinate-frame and orbital-mechanics validation phase, followed by OEM-first screening design. It should first define the frame/time standard and validation corpus, then compare the alert rule against independently derived, provenance-complete inputs. No application fixes were implemented in Phase 1B.
