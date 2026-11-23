# EPHEMERIS — Phase 2: Maneuver Detector Validation and Experiment Design

**Scope:** evidence review and experiment design only.  
**Evidence baseline:** `MANEUVER_DETECTION_AUDIT.md` (static audit) and `MANEUVER_DETECTION_AUDIT_RUNTIME.md` (Phase 1B snapshot at 2026-10-17 21:40:27.423191 UTC). The Phase 1B numbers below are preserved historical snapshot findings, not a new database query.  
**Code, database, Docker, configuration, and `.env` changes:** **none**. No backend, ingestion, background job, migration, seed operation, or `tmp/` script was run. No external dataset was downloaded.

## Executive recommendation

The current rule is **not scientifically defensible as a physical-maneuver attribution rule**. It is a reproducible two-point *inclination-change-rate signal* for 74 approximately reconstructable historical alerts, but it has no validated uncertainty model, no durable input-pair provenance, no independent labels, and no demonstrated separation of maneuvers from TLE-estimation variation.

Keep it, if retained at all before validation, explicitly labelled as an **experimental suspected orbital-element change** rather than a detected maneuver. Do not tune, retain, revise, or replace its `0.1 deg/day` threshold on the basis of its own alerts. The next safe phase is to build a provenance-complete, independently labelled offline validation corpus and run a pre-specified evaluation without changing production detection behavior.

Phase 1B establishes arithmetic consistency only: 74 reconstructed rates agreed with their persisted trigger values to `1e-10 deg/day`; 72 of those 74 pairs had gaps below 12 hours; 10 had absolute inclination deltas below 0.01 degrees; four reconstructed pairs repeated after cooldown expiry; and one alert had no usable pair provenance. None of those observations is a maneuver label, precision estimate, recall estimate, or false-positive rate.

## 1. Representative case set

The compact set below uses real identifiers and values from the Phase 1B report. “Approximate pair” means the current TLE was located through persisted `detail.curr_epoch` and the predecessor was selected as the latest same-object history row before `curr_epoch - 1 hour`. It is not proof of the detector's actual runtime input pair.

| ID | Selection purpose | Object / alert evidence | Approximate pair and signal | What it can test | Limitation |
|---|---|---|---|---|---|
| C1 | Small raw inclination change, short gap | STARLINK-34278, NORAD 64391; alert created 2026-08-03 18:54:27.601469 UTC | 2026-08-02 21:56:34.315566 -> 23:30:43.725599; 1.5693 h; 42.9959 -> 43.0026 deg; delta i `+0.0067 deg`; rate `0.10246734 deg/day` | Near-threshold sensitivity to a small element difference and short denominator | No independent event label; raw lines, source, fetched times, and detector input IDs are absent from alert provenance |
| C2 | Largest reconstructed inclination-rate alert | STARLINK-35643, NORAD 66456; alert created 2026-08-04 | 2026-08-03 07:00:46.759982 -> 08:35:00.024270; 1.5704 h; 42.9998 -> 42.9733 deg; delta i `-0.0265 deg`; rate `0.40500495 deg/day` | High-rate end of short-gap LEO-like constellation behavior | The report contains no independent maneuver timing or source-specific quality assessment |
| C3 | Longest reconstructed gap; distinct low-inclination regime candidate | GAOFEN-13 01, NORAD 46610; alert created 2026-08-28 | 2026-08-26 23:51:35.234804 -> 2026-08-27 23:48:40.921044; 23.9516 h; 0.2820 -> 0.0842 deg; delta i `-0.1978 deg`; rate `0.19819987 deg/day`; delta eccentricity `+0.0005610`; perigee/apogee `-25.2246 / +22.0664 km` | Sensitivity across a much longer gap and a materially different inclination regime | Orbit class must be independently derived and recorded; contextual element deltas are not maneuver proof |
| C4 | Large raw inclination change | KUIPER-00590, NORAD 69276; alert created 2026-08-03 05:42:23 UTC | 2026-08-02 14:00:01.999882 -> 22:00:01.999573; 8.0000 h; 51.9002 -> 52.0018 deg; delta i `+0.1016 deg`; rate `0.30480000 deg/day` | Larger raw plane-element change in a second constellation family | No independent label; reconstructed element changes are not an event record |
| C5 | Repeated identical approximate pair | ECHOSTAR 14, NORAD 36499 | TLE IDs `480174 / 467928`; alerts 2026-08-16 18:57:41.809602 and 2026-08-26 19:24:42.883382 UTC | Pair-level duplicate control and cooldown behavior | Phase 1B did not retain the pair epochs/raw element values in the report |
| C6 | Repeated identical approximate pair | ECHOSTAR 15, NORAD 36792 | TLE IDs `480184 / 467939`; same two alert timestamps as C5 | Pair-level duplicate control across a second object | Same provenance limitation as C5 |
| C7 | Repeated identical approximate pair | GALAXY 31, NORAD 54243 | TLE IDs `481688 / 469557`; two alerts on 2026-08-16 and 2026-08-26 UTC | Repeated-pair grouping; possible high-altitude communications-orbit family must be verified rather than inferred from name | Exact alert timestamps and pair epochs were not retained in the runtime report |
| C8 | Repeated identical approximate pair | HORN-R, NORAD 69507 | TLE IDs `471992 / 457762`; two alerts on 2026-08-16 and 2026-08-26 UTC | Duplicate handling in a fourth repeated pair | Exact alert timestamps and pair epochs were not retained in the runtime report |
| C9 | Provenance exception | IMAGE, NORAD 26113, alert ID 396850; created 2026-08-14 11:18:39.857926 UTC | Trigger `0.25 deg/day`; detail only `{ "note": "Deduplication test maneuver" }` | Negative engineering test: incomplete evidence must not reach a scientific metric denominator | Neither input TLE can be reconstructed from the alert; insertion path is unknown from database evidence |
| C10 | Non-alert history comparison | ISS, NORAD 25544 | 2026-10-13 02:41:20.970544 -> 19:43:22.113412; 17.0337 h; delta i `+0.0006 deg`; rate `0.000845 deg/day`; delta eccentricity `-0.0000014`; mean motion `+0.00009041 rev/day`; perigee/apogee `-0.0169 / -0.0360 km` | Low-rate history/control comparison and full context-feature calculation | It is **not** a confirmed non-maneuver label and cannot be used in a false-positive denominator |

### Reproducibility boundary

This table is enough to select and retrieve most cases from an immutable database snapshot by object and epoch (or by the four supplied TLE-ID pairs), but it is not a standalone scientific fixture. The Phase 1B report does not preserve, for every case:

- both `tle_history` IDs (C1–C4 and C10 lack them in the report);
- raw TLE lines/checksums, source and source catalogue version;
- `fetched_at` / ingestion timestamp and TLE age at processing;
- exact predecessor epoch for the original detector query rather than the retrospective approximation;
- detector code version, configuration snapshot, run identifier, or processing timestamp;
- an independently sourced label and its time interval.

The four repeated-pair rows demonstrate why alert rows are not independent observations. C5–C8 must each count as one input-pair event for algorithm evaluation, regardless of the two persisted alert records. A future physical-event cluster may group multiple distinct pairs from one object only under a documented temporal/evidence rule; that is separate from pair-level deduplication.

## 2. Independent-evidence inventory

This inventory intentionally excludes detector alerts and direct reuse of the detector's own TLE-difference evidence as “independent.”

| Path | Content found | Independent of the current detector? | Supports defensible maneuver/non-maneuver label? |
|---|---|---|---|
| `backend/rag.py` | Five hard-coded narrative incident entries: 2021 Kosmos 1408 ASAT/debris event, Kosmos 2542/2543 proximity activity, SJ-21/Compass G2 towing, 2007 Fengyun-1C ASAT, and general Starlink collision avoidance | Conceptually external historical claims, but repository text gives no URL, document, issuer, NORAD mapping for every subject, exact event window, or relationship to local TLE rows | **No.** Useful as a lead list only; not an auditable label corpus |
| `chroma_data/chroma.sqlite3` | Read-only inspection found only the `ephemeris_incidents` collection and the same five seed documents (`nudol-2021`, `kosmos-2542-2543-2019-2020`, `sj-21-2022`, `china-asat-2007`, `starlink-collision-avoidance`) | No additional independently sourced incident material; it mirrors the hard-coded seed corpus | **No.** No citations, label windows, or local object/TLE mapping |
| `backend/seed_ops.py` | Optional `SEED_DEMO_DATA=true` behavior deletes/reseeds fabricated alert/case records, including a mock Starlink maneuver alert marked `is_demo_data` | No; explicitly synthetic behavior | **No.** It is a contamination risk to exclude from future corpus construction, not a source of truth |
| `db_health_report.md`, `round2.txt`, `db_round2.sql`, `backend/db_health_check.py` | Health checks, ISS history printouts, alert distributions, and TLE integrity/SGP4 checks | No for event truth: they analyze the same database, detector output, or TLE sequences | **No.** Useful engineering/data-quality evidence only |
| `backend/propagation.py`, `ingestion/normalize.py`, `db/schema.sql` | TLE parsing, derived mean elements, SGP4 propagation utilities, schema | Independent implementation mechanics are possible to test; outputs still derive from the same TLE inputs | **No** for maneuver labels. Can support calculator/parser verification |
| `run_all_v2_verification.py`, `verification_results.txt`, `test_physics_telemetry.py`, `sim_test.js`, `sim_result.txt` | Launch planning, ascent trajectory, and route-verification artifacts | Unrelated to on-orbit maneuver validation | **No.** They do not provide TLE-pair labels or independent orbit-change references |
| `celestrak_queries.log`, `ingestion/celestrak_client.py` | Ingestion/source-access artifacts and a source client | A data-source trace, not event documentation or an independent truth catalogue | **No.** TLE origin alone does not label a two-point change |
| Installed `sgp4` reference test data noted by Phase 1 (`venv/Lib/site-packages/sgp4/SGP4-VER.TLE`) | SGP4 implementation/reference propagation fixture | Independent of the detector arithmetic but not a maneuver event corpus | **No** for detection performance; suitable only for propagation regression verification |

### Inventory conclusion

No repository-owned file provides a traceable, event-level, independently sourced `supported_maneuver` or `supported_non_maneuver` corpus aligned to local objects and time windows. Therefore this repository cannot currently establish precision, recall, specificity, false-positive rate, or a statistically validated threshold. The RAG corpus must not be promoted from narrative retrieval material into labels without preserving primary/authoritative source references and a documented object/time match.

## 3. Threshold-methodology assessment

### Current rule

```text
abs(current_inclination - previous_inclination) / elapsed_days >= 0.1 deg/day
```

The quantity is dimensionally a rate. Its dimensionally correct calculation and Phase 1B trigger reproduction do not make its physical interpretation valid.

| Issue | Evidence and consequence |
|---|---|
| Short observation intervals | 72 of 74 reconstructable historical alert pairs were below 12 hours; C1 crosses the threshold with only `0.0067 deg` of raw inclination change over 1.5693 h. Dividing a small two-point difference by a small elapsed time amplifies the rate. A lower bound of one hour limits an extreme denominator but does not establish a noise floor or a suitable sampling interval. |
| Rounded display versus stored precision | The detector persisted a full-precision trigger value but rounded values in JSON detail. A threshold-adjacent calculation cannot be reliably recomputed from a displayed/rounded inclination and rounded gap alone. Evaluation must retain raw parsed elements, full-precision timestamps, formula version, and a deterministic calculator result. |
| TLEs are fitted mean-element products | A difference between two catalogued mean inclinations is not an instantaneous measurement of a physical plane change. It can reflect fit updates, tracking geometry, drag-model/estimation differences, source changes, stale/late input, or other catalog effects. The repository supplies no uncertainty or correlation model for this difference. |
| Regime/object/source heterogeneity | Expected TLE behavior can differ with orbit regime, object class, maneuverability, source catalogue, element age, cadence, and history depth. The current single threshold is not stratified or supported by per-stratum distributions. Names such as ECHOSTAR, GALAXY, STARLINK, and KUIPER are not substitutes for recorded regime/source classifications. |
| Gap duration and TLE age | The implementation selects two recent rows subject only to a >1 h gap within a rolling history window. It has no explicit maximum comparison gap, no allowed TLE-age policy for this rule, and does not use fetch/ingestion time to identify late arrivals. A 1.57 h comparison and a 23.95 h comparison should not be presumed comparable. |
| Repeated pairs | C5–C8 show the exact reconstructed current/prior pair generated two alerts after roughly ten days. Those are repeated processing outcomes, not independent physical events, and would inflate event counts or apparent support if evaluated row-by-row. |
| Inclination alone | A genuine impulsive or low-thrust maneuver can change several orbital quantities, but an inclination difference alone cannot attribute thrust, purpose, direction, or even distinguish physical change from fitting variation. Conversely, many genuine maneuvers need not produce this rate signature. |
| Two points | A two-point rate cannot establish persistence, a discontinuity, or a change point. It cannot distinguish one anomalous TLE fit from a sustained post-event orbit change. A later experiment should compare it with multi-point residual/trend/change-point approaches rather than assume two points are sufficient. |
| Contextual elements | Eccentricity, mean motion, perigee, and apogee changes can describe the same pair and help triage candidates. They are not proof, are not presently detector inputs, and require source/frame/uncertainty context before being combined into a classification rule. C3 and C10 illustrate that such deltas exist without independently establishing a maneuver. |

The static audit also found that the source comment asserting a natural non-maneuver maximum of approximately `0.02 deg/day` is uncited locally. It is a hypothesis to test against labelled and stratified data, not a validated basis for `0.1 deg/day`.

## 4. Proposed event and provenance model

This is a design specification, not a schema migration or implementation instruction.

### 4.1 Immutable evaluation-event record

One **evaluation event** represents one unique detector comparison, keyed by a stable digest over at least:

```text
entity_id + previous_tle_history_id + current_tle_history_id
+ detector_algorithm_version + canonical_configuration_digest
```

The key prevents the same input pair from becoming multiple statistical samples when scheduled jobs run again. It is not automatically a physical-event identity. A separate `physical_event_cluster_id` may be assigned only under documented clustering rules and must retain all component pair events.

Required fields:

| Category | Required provenance |
|---|---|
| Object | Stable entity ID, NORAD/catalogue ID, recorded object type, orbit-regime classification method and version |
| Both TLE inputs | History IDs; raw line 1/line 2 or immutable content hashes and retrievable snapshot; epoch; source; source record/catalogue version if available; fetched/ingested time; parser/checksum status |
| Derived values | Full-precision inclination, eccentricity, mean motion, perigee, apogee, all raw deltas, exact elapsed seconds/days, rate formula and output, units, calculator library/version |
| Detector context | Detector algorithm/version/commit identifier, configuration digest and threshold, selection query version, processing timestamp, job/run ID, execution environment/time standard |
| Quality flags | Null/malformed fields, non-positive or out-of-policy gap, TLE age, source mismatch, late arrival, parser warning, provenance completeness |
| Evaluation status | Pair-level deduplication key, physical-event cluster ID if any, label status, label source IDs, label time interval/tolerance, reviewer and adjudication history |

No score denominator may silently drop records with incomplete provenance. Such records are reported as `unscorable_provenance` alongside their reason, as C9 would be.

### 4.2 Label taxonomy

| Label | Minimum evidence requirement | Not sufficient |
|---|---|---|
| `supported_maneuver` | Independent, citable source(s) identify the object and a maneuver/event window that overlaps a pre-declared tolerance around the candidate; source provenance, publication/access date, and matching rationale are stored | A detector alert, local TLE jump, uncited RAG narrative, object name, or analyst intuition |
| `supported_non_maneuver` | Independent evidence supports no maneuver over the defined candidate interval, or a rigorously curated baseline with documented evidence/coverage defines the interval as non-maneuver | Merely falling below the existing threshold, no public report found, or one quiet TLE pair |
| `unknown` | Default whenever evidence is missing, ambiguous, object/time mapping is inadequate, or sources disagree | Treating absence of evidence as evidence of no maneuver |
| `excluded_data_quality` | Pair cannot be evaluated due to missing/invalid provenance or predefined data-quality rule | Deleting the row from denominator without a count and reason |

For conflicting sources, retain `unknown` until a documented adjudication rule resolves the conflict; do not force binary labels.

## 5. Offline validation experiment protocol

### 5.1 Pre-registration and snapshot

1. Freeze an immutable, read-only TLE/history and alert snapshot; record snapshot ID/hash and all query definitions.
2. Freeze candidate algorithm variants, frame/time conventions, configuration grids, quality exclusions, pair-level key, event-window rules, and primary metric before examining holdout outcomes.
3. Acquire independent authoritative event sources only under a separately approved data-acquisition plan. Store citation, licence/access terms, source version, object identifier mapping, timestamp accuracy, and matching tolerance.

### 5.2 Inclusion and exclusion rules

Include a candidate pair only when both source rows, full epochs, source/fetch times, required raw elements, and deterministic calculator provenance are present. Preserve source/object/regime/gap/TLE-age stratum fields.

Exclude from **primary metric computation** only by pre-registered reasons such as malformed/unparseable TLEs, incompatible source/frame policy, nonexistent/zero/negative gap, missing mandatory provenance, or unresolvable object mapping. Report every exclusion count and row key. Do not exclude solely because an outcome is inconvenient or because it disagrees with the current rule.

Keep C9-like records in a separate engineering-quality denominator. Do not classify them as either maneuver or non-maneuver.

### 5.3 Event-level construction

1. Form all eligible adjacent or pre-specified comparison pairs according to the frozen selection policy.
2. Assign the stable pair key above; collapse exact repeated keys to a single evaluation event while retaining every detector-run occurrence as operational telemetry.
3. Optionally form a physical-event cluster only from independent event windows or a pre-specified object-time clustering policy. A cluster must never appear in more than one partition.
4. Store current detector output and independently computed candidate outputs separately. Neither is a label.

### 5.4 Train/calibration/holdout partitioning

Partition by **object**, not by TLE row or alert. All pairs, repeats, and physical-event clusters for one object belong to exactly one split. Where feasible, use grouped stratification by verified regime/source/gap band and a temporal holdout that occurs after calibration data. Preserve each independent-source campaign/event family in one split when linkage could create dependence.

- **Training/exploration:** characterize feature distributions and candidate models only.
- **Calibration:** select threshold(s), gap policy, and quality rules without access to final holdout labels.
- **Holdout:** locked until choices are frozen; evaluate once, with all `unknown` and exclusions reported.

If the labelled set is too small for a grouped holdout, do not substitute random row splits. Report descriptive, non-performance evidence and retain the experimental designation.

### 5.5 Engineering checks versus scientific validation

| Engineering check | Scientific-validation question |
|---|---|
| Exact recomputation from immutable input IDs, epochs, formula/config version | Does an alert correspond to an independently supported physical maneuver? |
| SGP4/parser checksum and frame/time consistency checks | Does the rule separate labelled maneuver from labelled non-maneuver events across strata? |
| Deduplication and no cross-split object/pair leakage | Does the chosen threshold generalize to unseen objects/events and a later time period? |
| Complete exclusion/unknown accounting | What is performance uncertainty and how does it vary by regime/source/gap? |

Passing engineering checks is necessary for reproducibility but is not scientific validation.

## 6. Metrics and fallback reporting

### Permissible only with eligible, independently labelled denominators

For `supported_maneuver`/`supported_non_maneuver` events with documented inclusion rules, report confusion counts first, then precision (positive predictive value), recall/sensitivity, specificity, false-positive rate, false-negative rate, balanced accuracy, and confidence intervals. Report detection latency relative to an independently documented event window only where that window has adequate timestamp precision. Stratify by orbit regime, object type, source, gap band, TLE-age band, and data-quality policy only when each stratum's label denominator is reported.

Do not compute those metrics when labels are `unknown`, when independent sources lack a matching time window, or when repeated pairs/object leakage remain. Avoid mixing pair-level and physical-event-level denominators.

### Fallback when labels remain insufficient

Report only:

- number of immutable eligible pairs and provenance-completeness rate;
- unique pair count, repeated-run count, and physical-event-cluster count if independently supportable;
- distributions of raw deltas, gaps, TLE ages, sources, and orbit-regime classifications;
- agreement between persisted and independently recomputed arithmetic;
- counts by `supported_maneuver`, `supported_non_maneuver`, `unknown`, and `excluded_data_quality`;
- case narratives with explicit evidence status.

This fallback may identify data-quality and sensitivity risks, but it must not be presented as detector accuracy.

## 7. Measurable acceptance gates for a future decision

The repository cannot responsibly choose a mission-specific numerical precision/recall target today; doing so without operational cost and label-quality requirements would be arbitrary. The following gates are nevertheless measurable and must be met before any retain/revise/replace decision is called scientific.

| Gate | Measurement | Retain / revise / replace implication |
|---|---|---|
| Reproducibility | 100% of scored events resolve both immutable TLE IDs, exact epochs, configuration digest, algorithm version, and recompute deterministically | Failure blocks scientific scoring; first revise provenance/engineering |
| Independence | Zero exact pair-key duplicates and zero object/cluster overlap across evaluation partitions | Failure blocks performance claims; revise event construction |
| Label auditability | 100% of scored binary labels carry source IDs, object mapping, time window/tolerance, and adjudication record | Failure blocks binary metrics; report only `unknown`/descriptive evidence |
| Denominator transparency | Every snapshot row is assigned exactly one accounting state: scored, `unknown`, or an explicit exclusion reason | Any unaccounted row blocks a conclusion |
| Statistical design | Before holdout access, record the primary metric, desired confidence-interval width, acceptable operating range, and a power/sample-size calculation appropriate to grouped events | If absent, holdout results cannot justify threshold selection |
| Generalization | On the locked grouped/temporal holdout, the frozen rule meets the pre-registered operating range with reported uncertainty overall and in required strata | If it misses only defined strata, revise a stratified policy or abstention rule; if it lacks useful separation, replace the rule rather than retune on holdout |
| Physical plausibility review | Independent references and multi-point/context analysis are stored for every claimed maneuver; ambiguous cases remain `unknown` | Reclassify unsupported claims; never use plausibility alone as a label |

Until all hard gates through label auditability are met, the only admissible product decision is: retain the feature as **experimental anomaly triage** or disable its scientific claim. A rule that meets engineering reproducibility but has insufficient labels is not “validated.”

## 8. Proposed next implementation phase (not executed)

1. Approve a data-governance plan for independent sources and an event-label schema.
2. Implement provenance capture and a non-production, offline event extractor that records both input TLE IDs and a configuration/version digest.
3. Create immutable fixtures for C1–C10 with raw inputs and expected arithmetic, clearly marked as unlabelled except where future independent evidence supports a label.
4. Build the grouped, leakage-safe evaluation harness and calculator cross-check.
5. Curate and adjudicate an independent corpus; only then calibrate candidate rules and evaluate once on held-out objects/events.
6. Decide whether to retain, revise, or replace the heuristic based on the pre-registered gates; do not make that decision from current detector alerts.

## Commands and files inspected in this phase

Commands were read-only repository inspection commands; no test runner, application, ingestion, backend, Docker action, SQL connection, or `tmp/` script was executed.

```powershell
Get-Content -Raw <Phase 2 brief>
Get-Content -Raw arectretrue\MANEUVER_DETECTION_AUDIT.md
Get-Content -Raw arectretrue\MANEUVER_DETECTION_AUDIT_RUNTIME.md
rg --files -g '!frontend/node_modules/**' -g '!venv/**' -g '!tmp/**'
rg -l -i --glob '!venv/**' --glob '!frontend/node_modules/**' --glob '!tmp/**' ...
Get-Content -Raw backend\seed_ops.py
Get-Content -Raw backend\seed_rag.py
Get-Content -Raw backend\rag.py
Get-Content -Raw backend\propagation.py
Get-Content -Raw backend\db_health_check.py
Get-Content -Raw db_health_report.md
Get-Content -Raw round2.txt
Get-Content -Raw verification_results.txt
Get-Content -Raw run_all_v2_verification.py
Get-Content -Raw test_physics_telemetry.py
Get-Content -Raw sim_test.js
Get-Content -Raw sim_result.txt
```

`chroma_data/chroma.sqlite3` was opened using SQLite URI `mode=ro` solely to list tables and inspect the persisted `ephemeris_incidents` collection. The repository reports, RAG seed/corpus, propagation utilities, health checker, ingestion source client, and unrelated launch-planning verification artifacts were classified above. Existing Phase 1 and Phase 1B reports were preserved unchanged.
