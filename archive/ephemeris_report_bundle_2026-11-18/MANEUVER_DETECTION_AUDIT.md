# EPHEMERIS maneuver-detection scientific audit — Phase 1

**Date:** 18 October 2026 (Asia/Kolkata)  
**Scope:** read-only source/schema inspection plus preserved historical database evidence.  
**Database runtime result:** blocked; no SQL was executed during this audit.

## 1. Executive verdict

**The implementation is a rate-threshold heuristic, not a scientifically validated maneuver detector.** Its inclination-rate arithmetic is dimensionally correct, but a rate alone cannot distinguish a maneuver from TLE element-estimation variation. Small inclination differences divided by short observation intervals can produce high rates; the current implementation admits gaps just over one hour and has no uncertainty/noise model, no robust multi-observation confirmation, and no independently labelled performance evaluation.

The detector also lacks reproducible input provenance: a `maneuver_detected` alert persists the current epoch but not the preceding epoch, TLE history IDs, TLE lines, catalogue snapshot or detector version. A later auditor cannot prove the exact pair selected by the scheduled detector once history changes or timestamps are rounded/ambiguous.

Current database conclusions are **unverified**. Docker’s `desktop-linux` API endpoint returned *permission denied* and TCP port 5435 is closed; strict safety requirements therefore prohibited runtime SQL. A pre-existing `arectretrue/db_health_runtime.md` is retained as historical evidence for **2026-10-17 20:13 UTC**, not as this audit’s recomputation.

## 2. Safety and execution statement

No application code, configuration, `.env`, schema, migration, Docker resource, database record, alert, ingestion process, background job or `tmp/` script was modified or executed.

The only new artifact is this report. No SQL connection/query was attempted after database reachability failed.

### Commands actually executed

```powershell
docker version
docker compose ps
Test-NetConnection -ComputerName 127.0.0.1 -Port 5435

# Static, read-only source/schema/evidence inspection
Get-Content backend\anomaly.py
Get-Content backend\main.py
Get-Content backend\routers\alerts.py
Get-Content backend\conjunction.py
Get-Content db\schema.sql
Get-Content arectretrue\db_health_runtime.md
Get-ChildItem venv -Recurse -Filter SGP4-VER.TLE
```

### Runtime failure

```text
permission denied while trying to connect to the docker API at
npipe:////./pipe/dockerDesktopLinuxEngine

POSTGRES_PORT_5435_TCP_SUCCEEDED=False
```

**Consequence:** Task B’s current alert counts, date range/status distribution, selected TLE pairs, gap statistics, duplicate analysis, history depths, and Task C’s real current alert cases were not recomputed. None of their requested denominators is fabricated below.

## 3. Source-code walkthrough — confirmed facts

### 3.1 Execution and scheduling

* The detector is `check_orbit_decay_and_maneuvers(conn)` in [`backend/anomaly.py`](../backend/anomaly.py), lines **56–195**.
* The FastAPI lifespan starts the anomaly loop only when `ENABLE_BACKGROUND_JOBS` resolves true; it defaults true if unset: [`backend/main.py`](../backend/main.py), lines **195–205**.
* The anomaly loop waits five minutes, obtains a pool connection, calls the maneuver/decay function, then waits 12 hours: [`backend/main.py`](../backend/main.py), lines **41–75**.
* It writes alerts. It is not a read-only analysis routine and was not invoked.

### 3.2 TLE selection and ordering

The SQL in [`backend/anomaly.py`](../backend/anomaly.py), lines **69–98**:

1. reads `tle_history` entries with `epoch > now() - interval '14 days'`;
2. partitions by `entity_id` and orders `epoch DESC`;
3. selects `rn = 1` as current and `rn = 2` as previous;
4. joins the pair for the same entity;
5. requires `current_epoch - previous_epoch > 3600` seconds;
6. requires both inclination values to be non-null.

Thus the detector uses only the two newest qualifying TLE epochs at processing time. There is a **strict lower gap bound of one hour**. There is no separate configurable upper-gap threshold; the two rows are both in the rolling 14-day window, so the effective maximum is less than roughly 14 days. It does not compare a full sequence, fit a trend, or require repeated corroboration.

The declared schema makes `(entity_id, epoch)` unique and indexes `(entity_id, epoch DESC)`: [`db/schema.sql`](../db/schema.sql), lines **30–52**. That protects exact duplicate epoch rows but does not establish validity of a TLE, prevent near-duplicate observations at different epochs, or establish observation independence.

### 3.3 Values read and formulas used

The selection projects `inclination_deg` and `perigee_km` only: [`backend/anomaly.py`](../backend/anomaly.py), lines **73–91**.

| Quantity | Formula/source | Units | Used for `maneuver_detected`? |
|---|---|---|---|
| Elapsed time | `EXTRACT(EPOCH FROM curr_epoch - prev_epoch) / 86400` | days | Yes |
| Inclination rate | `abs(curr_inc - prev_inc) / days_elapsed` | degree/day | Yes |
| Perigee drop | `prev_perigee - curr_perigee` | km | No—used by a separate decay rule |
| Decay rate | `perigee_drop / days_elapsed` | km/day | No—creates `orbit_decay_anomaly` |
| Eccentricity change | Not selected | — | No |
| Mean-motion change | Not selected | — | No |
| Apogee change | Not selected | — | No |

The inclination formula at lines **116–119** is mathematically rate-normalized and dimensionally correct. It does not make the resulting value statistically meaningful without a model for the uncertainty/correlation of the two element estimates. The perigee formula is at lines **150–165**. `MAX_DECAY_RATE_KM_PER_DAY = 50.0` is declared at line **46** but is not used in the actual condition; this is a confirmed dead/ineffective constant.

### 3.4 Thresholds, comparisons, and suppression

Confirmed constants in [`backend/anomaly.py`](../backend/anomaly.py), lines **31–53**:

| Rule | Threshold | Comparison | Additional condition |
|---|---:|---|---|
| `maneuver_detected` | 0.1 degree/day | `>=` | Non-null inclinations; gap >1 hour; no same-rule alert created in last 7 days |
| `orbit_decay_anomaly` | 5 km/day | `>=` | Perigee values available; rejects one high-drop condition only when current perigee >200 km, drop >15 km, and gap <1 day |

The source comments claim a 0.02 degree/day non-maneuver noise maximum and call the 0.1 threshold “virtually guaranteed” propulsion. These are source comments, not local evidence: no citation, reference dataset, fitted distribution, object/orbit-regime stratification, or uncertainty calculation accompanies them. They must be treated as **unverified hypotheses**.

Duplicate suppression is a lookback on `alerts.created_at`, not on the TLE epochs or a stable event identity: lines **120–129**. It suppresses one same-rule alert per entity for seven days. This can suppress a distinct event within the period, and it does not prove that alerts before/after seven days arise from distinct physical maneuvers.

### 3.5 Persistence, timestamps and provenance

For a maneuver alert, lines **130–148** insert:

* `entity_id`;
* rule `maneuver_detected`;
* full-precision `trigger_value` = calculated inclination rate;
* `threshold_value` = 0.1;
* JSON `detail` with rounded previous/current inclination, rounded rate, rounded elapsed days and **current epoch only**.

The `alerts` schema has `created_at DEFAULT now()` and no severity column: [`db/schema.sql`](../db/schema.sql), lines **58–70**. Therefore `created_at` is the insert/detection-processing timestamp, not necessarily either TLE epoch. The `detail.curr_epoch` is an observation epoch, but `detail` does not record the prior epoch, TLE row IDs, raw TLE lines, source/fetch timestamp, code version, or job/run ID.

**Confirmed provenance defect:** an alert’s persisted information cannot uniquely identify the detector input pair. Reconstructing the prior TLE later by “previous row before `curr_epoch`” is an approximation that assumes full immutable history and no precision/display ambiguity; it is not proof of the runtime query result.

### 3.6 Missing, stale and malformed inputs

* Missing inclination excludes a row pair in the SQL filter (lines **94–96**).
* Missing perigee does not block the inclination alert; it just skips the decay branch because the Python check is false (lines **151–153**).
* The detector has no explicit TLE checksum/parsing check, no explicit staleness threshold relative to processing time, no raw-line validation and no data-quality flag in maneuver alert detail.
* Exact same-epoch duplication is constrained by the schema, but no detector logic handles out-of-order arrival beyond sorting by orbital epoch.
* The detector filters epochs to the last 14 days but does not use `fetched_at`. A late-ingested old TLE can participate if its orbital epoch passes the rolling window, irrespective of its ingestion delay.

## 4. Schema and available observables

`tle_history` exposes the fields needed for a retrospective element-delta audit: epoch, inclination, eccentricity, mean motion, apogee, perigee, source and fetched time ([`db/schema.sql`](../db/schema.sql), lines **30–48**). `alerts` exposes a trigger, threshold, detail JSON, created time and workflow status, but no severity or detector-input foreign key (lines **58–68**).

This means a future read-only analysis can calculate the requested eccentricity, mean-motion, apogee and perigee changes, but cannot claim these were inputs to the maneuver decision. They were not selected by the detector query.

## 5. Database baseline — current recomputation unavailable

### Current snapshot

**Unavailable.** No current snapshot timestamp, total maneuver-alert count, alert date range, status split, unique-object count, case list, current TLE selection, gap distribution or missing-data denominator was computed in this audit.

### Preserved historical evidence only

`arectretrue/db_health_runtime.md` is an existing report generated **2026-10-17 20:13 UTC**. It is not overwritten and its results are not represented as current. Its historical observations were:

| Historical metric | Value in existing report | Audit interpretation |
|---|---:|---|
| `maneuver_detected` alerts | 75 across 65 objects | Historical only; not recomputed. |
| Alerts over <12 h gap | 72 of 75 | Consistent with short-gap rate amplification concern; not proof of false positives. |
| Alerts with raw inclination change <0.01° | 10 | Small raw change can exceed a rate threshold over a short gap; exact records unavailable in this audit. |
| Reported rate percentiles | p50 0.140, p90 0.284, p99 0.393 degree/day | Historical distribution, not a labelled performance metric. |
| Historical detector output | latest listed `maneuver_detected` at 2026-10-14 17:10 UTC | This is alert creation/detection time, not necessarily a TLE epoch. |
| ISS history depth | 42 TLEs; 3 in the prior 30 days | Historical report snapshot only. |

The same report records 32,758 consecutive-pair spacings over 30 days with p10/p50/p90 `[20.32, 32.042, 597.167]` hours. That catalog-wide statistic and the maneuver-alert short-gap statistic need current recomputation and stratification by object/orbit class before use in a scientific conclusion.

## 6. Representative real historical records

Because current database access is blocked, the only real records inspectable in this phase are the preserved ISS rows printed by the historical health report. They are **not identified maneuver-alert cases** and cannot establish detector sensitivity/specificity.

| Object | TLE epochs (UTC) | Printed inclination/perigee | Approximate delta/rate from printed values | Detector outcome available? |
|---|---|---|---|---|
| ISS (NORAD 25544) | 2026-10-13 02:41 → 2026-10-13 19:43 | 51.632°/415.527 km → 51.633°/415.511 km | Δi ≈ +0.001°, 17.03 h, ≈0.00141°/day; perigee drop ≈0.016 km, ≈0.023 km/day | No alert linkage in report; both rates are below current thresholds using rounded data. |
| ISS (NORAD 25544) | 2026-09-09 04:13 → 2026-09-09 10:24 | 51.629°/416.090 km → 51.630°/416.116 km | Δi ≈ +0.001°, 6.18 h, ≈0.00388°/day; perigee increases ≈0.026 km | No alert linkage in report; demonstrates why output rounded to 0.001° is insufficient to audit small-rate behavior. |
| ISS (NORAD 25544) | 2026-08-27 03:27 → 2026-09-09 04:13 | 51.633°/412.518 km → 51.629°/416.090 km | Δi ≈ −0.004°, 13.03 d, ≈0.00031°/day; perigee increases ≈3.572 km | No alert linkage in report; a perigee rise is not detected by either current rule. |

These rows cannot establish whether a reboost occurred: element changes may reflect actual maneuvers, drag/perturbations, estimation changes, different TLE fits, timing differences or rounding. The detector does not consume apogee, eccentricity or mean motion to resolve that ambiguity.

No current representative maneuver-alert object, no small/large alert-linked inclination case, and no alert-linked large-gap case could be selected without querying the database. They are intentionally absent rather than fabricated.

## 7. Scientific assessment

### What is established

* The detector takes an absolute two-point inclination difference and divides by actual epoch separation in days. The arithmetic is correct as a rate calculation.
* It explicitly avoids the known J2 RAAN-precession false-positive mechanism.
* A one-hour lower bound and seven-day cooldown exist.
* Historical evidence shows the previous dataset included a high proportion of alert pairs under 12 hours.

### What is suspect

1. **Short-gap amplification (high scientific risk).** If a two-point difference has nonzero estimation variation, dividing by a small time interval magnifies it. A one-hour minimum does not demonstrate enough separation for a stable inclination-change signal. The historical 72/75 short-gap figure makes this a priority investigation, not a confirmed false-positive rate.
2. **Two-point/noise ambiguity (high).** There is no multi-point confirmation, robust fit, per-orbit-class noise model, covariance, fit-quality, source-quality or TLE-age condition.
3. **Threshold justification (high).** The “0.02°/day maximum natural noise” and five-times factor have no cited independent evidence in the code/repository found during this audit.
4. **Misleading semantics (high).** An inclination-rate exceedance is stored as `maneuver_detected`, a label stronger than the available evidence supports. At most it is a candidate/suspected change until validated against independent data.
5. **Reproducibility/provenance (high).** The missing prior epoch/TLE IDs prevent exact later reproduction of the detector input.
6. **Cooldown semantics (medium).** Cooldown is based on processing time, not an event/pair identity. It can either merge distinct events or issue recurring alerts for one underlying effect after seven days.
7. **Decay distinction (medium).** Decay is a separate rule, so the inclination maneuver decision does not directly confuse perigee loss with inclination change. But both are two-point, threshold-only signals without a labelled validation set; a decay alert is not itself proof of a retrograde maneuver.
8. **Dead constant (medium).** `MAX_DECAY_RATE_KM_PER_DAY` is declared but unused, indicating the documented data-quality policy is not fully implemented.

### What remains unverified

* Current alert counts and gaps;
* whether the historical 75 alerts persist and what their underlying pairs were;
* trigger-value agreement with persisted history;
* duplicate/repeated-alert frequency for similar changes;
* detector precision, recall, false-positive or false-negative rate;
* whether any detector alert corresponds to an independently documented maneuver.

No accuracy metric is claimed. A labelled dataset is required before estimating any detection-performance metric.

## 8. Independent reference evidence

The repository does not contain a project-owned, labelled maneuver-validation corpus or independent documented maneuver fixtures. The installed `sgp4` package contains `venv/Lib/site-packages/sgp4/SGP4-VER.TLE`, and its dependency unit suite previously passed. That file is relevant to SGP4 propagation verification, **not** to validating this detector’s thresholds or classifying a TLE difference as a maneuver.

The historical database report and the detector’s own output are not independent evidence of detector performance. No external data were fetched.

## 9. Read-only query methodology for the blocked runtime step

When Docker/PostgreSQL access is restored, use an explicitly read-only repeatable-read transaction and roll it back:

```sql
BEGIN TRANSACTION READ ONLY;
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
SELECT clock_timestamp() AS snapshot_utc;
-- run the audit SELECT statements below
ROLLBACK;
```

Required queries should include:

```sql
-- Current alert denominator, time range, status and unique objects
SELECT count(*) AS alerts,
       min(created_at) AS first_created_at,
       max(created_at) AS last_created_at,
       count(DISTINCT entity_id) AS objects
FROM alerts WHERE rule = 'maneuver_detected';

SELECT status, count(*)
FROM alerts WHERE rule = 'maneuver_detected'
GROUP BY status ORDER BY status;

-- Reconstruct an approximation only: detail supplies current epoch, then find its predecessor.
-- It cannot prove the exact runtime selection without persisted input IDs.
WITH ma AS (
  SELECT a.*, NULLIF(a.detail->>'curr_epoch','')::timestamptz AS curr_epoch
  FROM alerts a WHERE a.rule='maneuver_detected'
)
SELECT ma.id AS alert_id, e.norad_id, e.name, ma.created_at, ma.trigger_value,
       ma.threshold_value, ma.detail,
       cur.epoch AS reconstructed_curr_epoch, prev.epoch AS reconstructed_prev_epoch,
       extract(epoch FROM cur.epoch-prev.epoch)/3600.0 AS gap_hours,
       cur.inclination_deg-prev.inclination_deg AS delta_inclination_deg,
       abs(cur.inclination_deg-prev.inclination_deg) /
          NULLIF(extract(epoch FROM cur.epoch-prev.epoch)/86400.0, 0) AS rate_deg_day,
       cur.eccentricity-prev.eccentricity AS delta_eccentricity,
       cur.mean_motion_rev_per_day-prev.mean_motion_rev_per_day AS delta_mean_motion,
       cur.perigee_km-prev.perigee_km AS delta_perigee_km,
       cur.apogee_km-prev.apogee_km AS delta_apogee_km
FROM ma
JOIN entities e ON e.id=ma.entity_id
LEFT JOIN tle_history cur ON cur.entity_id=ma.entity_id AND cur.epoch=ma.curr_epoch
LEFT JOIN LATERAL (
  SELECT * FROM tle_history h
  WHERE h.entity_id=ma.entity_id AND h.epoch < cur.epoch
  ORDER BY h.epoch DESC LIMIT 1
) prev ON true
ORDER BY ma.created_at, ma.id;
```

The runtime report must count missing `curr`, missing `prev`, null elements and non-positive gaps separately. It must label the reconstructed pair “approximate provenance,” not the exact detector input, unless future code persists the pair IDs.

## 10. Next-phase validation plan and acceptance criteria

1. **Acquire a read-only database snapshot.** Acceptance: one rolled-back report records snapshot time, all denominators, exact SQL, DB version and the query result hashes; no record changes.
2. **Add alert-input provenance design.** Before implementation, specify `current_tle_history_id`, `previous_tle_history_id`, detector version/configuration and processing-run ID. Acceptance: a proposed schema/API design lets an auditor reproduce every stored rate exactly.
3. **Construct independent labels.** Curate documented maneuver/no-maneuver/re-entry cases with source references and pre/post TLE sequences. Acceptance: each label has provenance, an allowable timing tolerance and an explicit unknown category.
4. **Measure a stratified two-point noise baseline.** Segment by orbit regime, object type, TLE age, source and gap band. Acceptance: threshold policy is supported by held-out distributions, or the detector is labelled experimental.
5. **Require temporal confirmation.** Evaluate two-point, three-or-more-point, and residual/change-point alternatives without tuning on the final holdout. Acceptance: report precision/recall only for labels with defensible ground truth; otherwise report support/contradiction/unknown counts.
6. **Define safe alert semantics.** Acceptance: UI/API wording calls unverified events `suspected orbital-element change` and exposes input epochs, gap, raw deltas, source/TLE ages and evidence limits.

No remediation is implemented in this phase.
