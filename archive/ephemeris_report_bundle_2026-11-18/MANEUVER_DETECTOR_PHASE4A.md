# EPHEMERIS — Maneuver Detector Phase 4A: Minimal Detector Provenance

**Status:** implementation and offline verification complete.  No live database,
API process, ingestion, background job, migration, or Docker resource was run or
changed during this phase.

## Scope and pre-edit inspection

This phase read the Phase 1 static and runtime audits and Phase 2/3 reports, then
inspected `backend/anomaly.py`, `backend/routers/alerts.py`, `backend/db.py`,
`backend/config.py`, `backend/main.py`, `backend/schemas.py`, `db/schema.sql`,
and the repository migration files.

The current maneuver path works as follows:

1. It selects the two newest `tle_history` rows per entity whose epochs are in
   the most recent 14 days, ordered by epoch descending.
2. It requires an epoch gap strictly greater than 3,600 seconds and non-null
   inclination values.
3. It computes `abs(current_inclination - previous_inclination) / elapsed_days`
   and emits when the rate is **greater than or equal to 0.1 deg/day**.
4. Before insert, it applies the existing seven-day `alerts` cooldown keyed only
   by entity and rule.
5. It writes a `maneuver_detected` row with the computed rate and a JSONB
   `detail` document.

The pre-existing alert did not retain either selected `tle_history.id`; Phase 3
reconstructed pairs therefore must not be considered the original detector
inputs.  This change captures the actual pair selected at future runtime.

`alerts.detail` is already JSONB in `db/schema.sql`, and `AlertOut.detail` is
already a general dictionary.  A namespaced nested object is consequently the
smallest compatible storage change: no column, table, API-model, or physical
database migration is needed.  Existing alerts retain their unchanged `detail`
objects and are valid API responses.

### Risks identified before implementation

- Altering the cooldown or adding a unique constraint would change alert
  frequency and historical behaviour.  Neither was done.
- A database backfill would have to guess historic pair selection.  No backfill
  was attempted.
- Raw TLE lines are potentially unnecessary duplication.  This implementation
  stores versioned hashes and immutable history IDs instead.
- This workspace has no recoverable Git metadata, so a source revision cannot
  be derived reliably.  It is represented explicitly as unavailable unless a
  deployment supplies `EPHEMERIS_SOURCE_REVISION`.

## Implemented provenance model

Newly inserted `maneuver_detected` alert details retain every legacy field
(`type`, `prev_inc_deg`, `curr_inc_deg`, `inc_rate_deg_per_day`, `days_elapsed`,
and `curr_epoch`) and add `detail.provenance`.

`provenance` is JSON-serializable and contains:

- `schema_version`: `maneuver-provenance-v1`.
- `provenance_status`: `complete` or `incomplete`, plus explicit
  `quality_warnings`.
- Entity primary ID and NORAD/catalogue ID when present.
- Both selected `tle_history` IDs, epochs, source and fetch timestamp when
  available.
- Previous/current raw-TLE hashes.  Each is SHA-256 of the UTF-8 bytes of
  `ephemeris-tle-lines-v1`, a NUL separator, line 1, a newline, then line 2.
  The algorithm and format identifier are persisted with the hash.
- Exact elapsed seconds, full (unrounded) calculation inputs, signed
  inclination delta, absolute rate, threshold, and `>=` comparison rule.  The
  legacy display fields remain rounded exactly as before.
- Algorithm version `inclination-rate-v1`; source revision is recorded only
  when `EPHEMERIS_SOURCE_REVISION` is set by the deployment environment.
- A canonical configuration dictionary and its SHA-256 digest.  It includes
  the threshold, comparison operator, cooldown, history window, gap rule,
  pair selection, null policy, and rate formula.
- A UTC processing timestamp and one UUID run identifier per detector
  invocation.

An absent ID, epoch, line, calculation input, or rate makes the status
`incomplete`; no comparison key is fabricated.  An unavailable source revision
is a quality warning, but does not make otherwise verifiable input provenance
incomplete.

## Stable comparison key and existing deduplication

The persisted comparison key is:

```
SHA-256(canonical JSON {
  entity_id,
  previous_tle_history_id,
  current_tle_history_id,
  algorithm_version,
  configuration_sha256
})
```

Canonical JSON uses lexicographically sorted keys and compact separators.  The
key intentionally excludes the run ID and processing time, so repeated runs of
the same comparison can be identified.  Changed input IDs, algorithm version,
or configuration digest produce a different key.

The existing seven-day entity/rule cooldown query is unchanged.  This phase
does **not** add a comparison-key unique constraint, query it for suppression,
or delete historical duplicates.  That preserves current alert frequency.  A
future deduplication policy would need an explicit product decision, a safe
query/index design for JSONB data, deployment review, and separate testing.

## Files changed

| File | Change |
| --- | --- |
| `backend/anomaly.py` | Selects the already-used TLE rows' IDs, raw lines, source/fetch metadata and NORAD ID; appends namespaced provenance when a new maneuver alert is written.  Pair-selection criteria, `0.1 deg/day` threshold, inclusive comparison, cooldown query, and classifier are unchanged. |
| `backend/maneuver_provenance.py` | New dependency-free canonical hashing, configuration, comparison-key, completeness, and legacy-detail composition helpers. |
| `arectretrue/phase4a_offline/test_maneuver_provenance.py` | New offline standard-library test suite, including an in-memory fake connection that runs the real detector coroutine without a database or event loop. |
| `arectretrue/MANEUVER_DETECTOR_PHASE4A.md` | This implementation report. |

No database schema or migration file changed, and no migration was applied.

The verification commands also regenerated these Python bytecode cache files;
they are not source deliverables and were deliberately left in place rather
than cleaned during this safety-constrained phase:

- `backend/__pycache__/anomaly.cpython-313.pyc`
- `backend/__pycache__/maneuver_provenance.cpython-313.pyc`
- `backend/__pycache__/schemas.cpython-313.pyc`
- `arectretrue/phase4a_offline/__pycache__/test_maneuver_provenance.cpython-313.pyc`

## Verification performed

Executed from `D:\Downloads\ephemeris1`:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s arectretrue\phase4a_offline -p 'test_*.py' -v
.\venv\Scripts\python.exe -m unittest discover -s arectretrue\phase3_offline -p 'test_*.py' -v
.\venv\Scripts\python.exe -m py_compile backend\maneuver_provenance.py backend\anomaly.py backend\schemas.py
```

Results:

- Phase 4A: **8 tests passed** in 0.002 seconds.
- Preserved Phase 3 offline regression suite: **6 tests passed** in 0.014
  seconds.
- `py_compile`: succeeded with no output.

The Phase 4A tests verify exact TLE ID and epoch capture, raw-hash and
configuration-digest determinism, elapsed-time/rate/signed-delta capture,
stable and distinct comparison keys, legacy/API `detail` compatibility,
explicit incomplete provenance, and the real detector coroutine at its existing
inclusive 0.1 deg/day boundary.  Tests use no database, so they make no claim
that a live deployment has emitted a provenance-bearing alert.

An initial attempted version of the detector mock test used `asyncio.run`.
Windows' Proactor event-loop creation blocked in this audit sandbox while
creating its self-pipe.  The final test drives only immediately completing fake
connection awaitables directly; it has no network or database side effects.
This is a test-environment limitation, not a database or detector result.

## Backward compatibility and migration considerations

- Historical alerts have no `provenance` key and remain readable because the
  public response schema accepts `detail: dict`.
- Existing consumers that read legacy top-level keys see the same names and
  rounded values as before.  Consumers may opt into the new nested key.
- The existing numeric `trigger_value` still receives the unrounded calculated
  rate.  The classifier, threshold, SQL pair ordering/window, and cooldown are
  unchanged.
- No automatic historic provenance reconstruction or data write occurs.
- JSONB requires no DDL for the nested field.  If comparison-key lookup becomes
  operationally important, an index should be proposed and tested separately;
  it is not part of this focused change.

## Known limitations

- Only alerts generated after deployment can contain exact runtime pair
  provenance.  Previous alert inputs remain unrecoverable unless independent
  records identify them.
- Input hashes verify content only if the referenced `tle_history` records are
  retained and treated as immutable; this phase does not enforce that policy.
- A source revision is unavailable in this non-Git workspace unless the
  deployment deliberately injects one.  The warning makes that absence visible.
- The detector remains a heuristic signal, not proof of a physical maneuver;
  Phase 4A adds traceability, not scientific validation or ground-truth metrics.

## Safe rollout procedure and approvals still required

1. Review and merge the focused code change.
2. Optionally have the build/deployment process set
   `EPHEMERIS_SOURCE_REVISION` to the immutable release commit or artifact
   identifier.  This is a deployment configuration decision; this phase did
   not edit `.env`.
3. In an approved isolated staging database, enable only the normal controlled
   detector path and inspect a newly written alert's `detail.provenance`.  Do
   not use production data or migrations as a test bed.
4. Obtain approval before enabling the change in a database-writing production
   detector, changing deduplication, adding any index/constraint, or backfilling
   historical alerts.

No manual approval is required for the completed offline source/test/report
changes.  Deployment and any operation that can write future alerts require
the approvals above.
