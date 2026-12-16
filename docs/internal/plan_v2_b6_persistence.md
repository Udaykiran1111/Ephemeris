# Plan V2, step B6: persistence of V2 sweeps (2026-11-26)

**Status:** built and tested on a scratch copy. **Migration 011 is NOT applied to the live database**; that waits for your approval. Until it is applied, the API behaves as before: sweeps live in memory, the saved list is empty, and every finished job says "Sweeps are not saved yet: migration 011 has not been applied to this database."

## 1. Design

| Requirement | How |
|---|---|
| New table | `plan_sweep_runs` (migration `db/migrations/011_plan_sweep_runs.sql`, down file `011_plan_sweep_runs.down.sql`) |
| What is stored | One row per **finished** sweep job: COMPLETED, FAILED, CANCELLED or STOPPED. A job cancelled while still queued never ran and is not stored. |
| Summary for the UI | `summary_gzip`: the whole sweep summary as gzip-compressed JSON. That covers the per-second verdict runs, the per-second closest-approach arrays (resolved and low-confidence), the object lookup, the intervals and the unresolved list. Alongside it are `summary_bytes` (uncompressed size) and `summary_sha256`, which is checked on every read. Present only for COMPLETED (a CHECK constraint). A single-liftoff job stores its V1-shaped result the same way. |
| Owner | `owner_user_id` = the JWT subject of the user who started the sweep |
| Scope | `data_scope` (`shared` / `owner`) and `element_sources` |
| Model | `radius_model_name` (e.g. `radius-v3`), the full `radius_model` label, `max_element_age_days` |
| Trajectory | `trajectory_sha256`: SHA-256 of the V2 document as canonical JSON (sorted keys, no spaces, UTF-8). Also `synthetic`, `name`, `kind` (`window` / `single`). |
| Window | `window_start_utc`, `window_end_utc` (CHECK end ≥ start), `liftoff_times` |
| Element-set snapshot | `element_snapshot_utc` = the newest successful required-group fetch the sweep read (ingestion `last_success_at`). `catalogue_snapshot` holds the ingestion run ids and finish times per feed, as for saved screens. |
| List view without decompressing | `created_at`, `status`, `window_outcome`, `liftoff_seconds` (counts), `unresolved_total`, `error`, `engine` (stats) |
| Visibility | Every read is `WHERE owner_user_id = <requester>`, plus `AND data_scope <> 'owner'` unless the request is in owner scope. Anyone else gets **404**, so existence is not disclosed. The Python store repeats the check. |
| Retention | AFTER INSERT trigger `plan_sweep_runs_retain`: keeps the newest **20** rows per `owner_user_id` (by `created_at`, then `id`) and **deletes** the rest. `RETENTION_PER_USER = 20` in the code; a test ties the two together. |
| Never updated | BEFORE UPDATE trigger raises. Rows are only inserted, and deleted by retention. |
| Export | `GET /plan/v2/saved-sweeps/{id}/export` (JSON attachment, with the 18 SDS warning at the top). **Refused with 403 for owner-scope sweeps** through the same `ensure_exportable` as screens. Visibility (404) is checked first. |
| Public deployment | `deployment_check` now also refuses to start if any owner-scope sweep exists (Oracle rule). |
| Down | Refuses while any row exists ("export and review them before reverting 011"), as 007's down does. |

**Conflict with a standing rule.** Standing rule 1 says database rows are never deleted. The retention you asked for deletes rows, so **this table is the single, explicit exception**, by your decision of 2026-11-26. It is stated in the migration header and the table comment. No other table is touched.

**API** (all need an analyst token):

| Route | What |
|---|---|
| `GET /plan/v2/saved-sweeps` | The requester's sweeps, newest first; metadata only. While 011 is not applied it returns `note` explaining why the list is empty. |
| `GET /plan/v2/saved-sweeps/{id}` | One sweep with its decompressed summary. 404 unless visible. |
| `GET /plan/v2/saved-sweeps/{id}/export` | JSON download; 403 for owner scope |
| `GET /plan/v2/sweeps/{job_id}` | Unchanged, plus `saved`: `{"saved": true, "id": …}` or `{"saved": false, "reason": …}`. A save failure is reported, never raised, and never changes the sweep's own status. |

**UI:** the Sliding-window panel gets a third card, "C · Saved sweeps (yours only, newest 20 kept)". Each row shows the window start, status, CLOSE/CANNOT/CLEAR seconds, radius model, SYNTHETIC and owner-only. Click a row to show the saved result (strip, intervals). Per-second detail needs a live sweep, and the page says so. Each completed row has an Export link, refused for owner-only sweeps. After a run, the input column says "Saved as sweep #N" or gives the reason it was not saved.

## 2. Full SQL

### `db/migrations/011_plan_sweep_runs.sql`

```sql
BEGIN;

CREATE TABLE IF NOT EXISTS plan_sweep_runs (
    id                    bigserial   PRIMARY KEY,
    created_at            timestamptz NOT NULL DEFAULT now(),
    owner_user_id         text        NOT NULL CHECK (length(owner_user_id) BETWEEN 1 AND 200),
    data_scope            text        NOT NULL DEFAULT 'shared' CHECK (data_scope IN ('shared', 'owner')),
    element_sources       jsonb,
    status                text        NOT NULL CHECK (status IN ('COMPLETED', 'FAILED', 'CANCELLED', 'STOPPED')),
    kind                  text        NOT NULL CHECK (kind IN ('window', 'single')),
    name                  text        CHECK (name IS NULL OR length(name) <= 120),
    trajectory_sha256     text        NOT NULL CHECK (trajectory_sha256 ~ '^[0-9a-f]{64}$'),
    synthetic             boolean     NOT NULL,
    window_start_utc      timestamptz NOT NULL,
    window_end_utc        timestamptz NOT NULL,
    liftoff_times         integer     CHECK (liftoff_times IS NULL OR liftoff_times >= 1),
    radius_model_name     text        NOT NULL,
    radius_model          text,
    max_element_age_days  real        NOT NULL CHECK (max_element_age_days > 0),
    element_snapshot_utc  timestamptz,
    catalogue_snapshot    jsonb       NOT NULL DEFAULT '{}'::jsonb,
    window_outcome        text        CHECK (window_outcome IS NULL OR window_outcome IN ('CLOSE_APPROACH', 'CANNOT_SCREEN', 'CLEAR')),
    liftoff_seconds       jsonb,
    unresolved_total      integer     CHECK (unresolved_total IS NULL OR unresolved_total >= 0),
    summary_gzip          bytea,
    summary_bytes         integer     CHECK (summary_bytes IS NULL OR summary_bytes > 0),
    summary_sha256        text        CHECK (summary_sha256 IS NULL OR summary_sha256 ~ '^[0-9a-f]{64}$'),
    error                 text,
    engine                jsonb,
    CONSTRAINT plan_sweep_runs_window_order CHECK (window_end_utc >= window_start_utc),
    CONSTRAINT plan_sweep_runs_summary_iff_completed CHECK ((status = 'COMPLETED') = (summary_gzip IS NOT NULL)),
    CONSTRAINT plan_sweep_runs_summary_meta CHECK (
        (summary_gzip IS NULL) = (summary_bytes IS NULL) AND (summary_gzip IS NULL) = (summary_sha256 IS NULL))
);

CREATE INDEX IF NOT EXISTS plan_sweep_runs_owner_recent ON plan_sweep_runs (owner_user_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS plan_sweep_runs_owner_scope ON plan_sweep_runs (id) WHERE data_scope = 'owner';

-- (eight COMMENT ON … statements: see the file)

CREATE OR REPLACE FUNCTION plan_sweep_runs_retain() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM plan_sweep_runs
    WHERE owner_user_id = NEW.owner_user_id
      AND id NOT IN (
          SELECT id FROM plan_sweep_runs
          WHERE owner_user_id = NEW.owner_user_id
          ORDER BY created_at DESC, id DESC
          LIMIT 20);
    RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION plan_sweep_runs_no_update() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'plan_sweep_runs rows are never updated (insert a new sweep instead)';
END $$;

DROP TRIGGER IF EXISTS plan_sweep_runs_retain ON plan_sweep_runs;
CREATE TRIGGER plan_sweep_runs_retain AFTER INSERT ON plan_sweep_runs
    FOR EACH ROW EXECUTE FUNCTION plan_sweep_runs_retain();
DROP TRIGGER IF EXISTS plan_sweep_runs_no_update ON plan_sweep_runs;
CREATE TRIGGER plan_sweep_runs_no_update BEFORE UPDATE ON plan_sweep_runs
    FOR EACH ROW EXECUTE FUNCTION plan_sweep_runs_no_update();

INSERT INTO schema_migrations (version, description)
VALUES ('011', 'plan_sweep_runs: persisted Plan V2 sweeps (owner-only, newest 20 per user)')
ON CONFLICT (version) DO NOTHING;

COMMIT;
```

### `db/migrations/011_plan_sweep_runs.down.sql`

```sql
BEGIN;
DO $$
BEGIN
    IF to_regclass('public.plan_sweep_runs') IS NOT NULL
       AND EXISTS (SELECT 1 FROM plan_sweep_runs) THEN
        RAISE EXCEPTION 'plan_sweep_runs has rows; export and review them before reverting 011';
    END IF;
END $$;
DROP TABLE IF EXISTS plan_sweep_runs;
DROP FUNCTION IF EXISTS plan_sweep_runs_retain();
DROP FUNCTION IF EXISTS plan_sweep_runs_no_update();
DELETE FROM schema_migrations WHERE version = '011';
COMMIT;
```

## 3. Scratch test (copy of live, 2026-11-26)

**Scratch copy:** `ephemeris_scratch_011` was made by `createdb` + `pg_dump ephemeris | psql`. pg_dump is read-only on live. The copy took 15 s and holds migrations 003…010 and 724,563 element sets.

| Step | Result |
|---|---|
| up | OK: the table, 2 indexes, 2 functions, 2 triggers, and `schema_migrations` row 011 |
| down (empty) | OK: table, functions and the 011 row removed |
| up again | OK |
| up re-run (idempotent) | OK, no change (`INSERT 0 0`) |
| down with rows present | **Refused**: "plan_sweep_runs has rows; export and review them before reverting 011". The rows stayed intact. |
| live database | **Untouched**: no `plan_sweep_runs`, no 011 in `schema_migrations` (checked after the scratch work) |

**Behaviour checks** with the real store code against the real table, using `tools/db/verify_migration_011.py` (which refuses any non-scratch database). **19/19 OK:**
- table and 011 row present;
- summary round trip, byte-exact JSON, for 4 real sweep summaries;
- a CANCELLED row saved without a summary;
- **retention:** 25 inserts for one user leave **20**, exactly the newest 20, and the other user's rows are untouched;
- **visibility:** another user gets nothing; the list is per user; an owner-scope sweep is hidden in shared scope and visible in owner scope;
- **export:** refused for the owner-scope sweep, allowed for a shared one;
- **integrity:** UPDATE blocked; COMPLETED without a summary refused; an inverted window refused.

## 4. Size and storage

Measured on scratch, using the real summaries of the read-only live synthetic sweeps (2-h window, 7,201 liftoff seconds):

| Sweep | Summary JSON | Stored (gzip) | Row on disk |
|---|---:|---:|---:|
| 550 km (CLOSE_APPROACH-heavy) | 677,744 B | 97,849 B | **98.5 KB** |
| 1,200 km | 514,407 B | 63,310 B | 63.9 KB |
| 2,500 km (CANNOT_SCREEN-heavy) | 436,155 B | 46,390 B | 47.0 KB |

gzip compresses these summaries by 7–10×. A failed or cancelled row with no summary is under 1 KB.

**Storage for 20 sweeps per user:**

| Window length | Per sweep | 20 per user |
|---|---:|---:|
| 2 h (measured) | 47–98 KB | **0.9–2.0 MB** |
| 6 h (estimated, not measured) | about 150–290 KB | about **3–6 MB** |

- **6-h estimate:** about 3× the per-second arrays; intervals and lookups grow less than linearly.
- **Overheads:** the indexes add under 1 KB per row. Rows deleted by retention occupy space until autovacuum reclaims it, which is at most a few rows per user at a time.
- **Totals:** even 50 users at the 6-h maximum would be about 300 MB, against a database of 662 MB today.

## 5. Tests

- **`tests/test_sweep_store.py`** (20 tests):
  - pack/unpack and tamper detection, compression ratio;
  - canonical hash, visibility rules;
  - the migration file: retention equals the code constant, required columns, triggers, the down refusal, owner filters in the SQL;
  - save: not applied / no identity / completed / cancelled;
  - the tracker hook: saved recorded, save failure reported not raised;
  - the public deployment check refuses owner sweeps;
  - endpoints: 401, the "not applied" note, 404 for other users (get and export), 403 export for owner scope, a shared export carrying the warning.
- **Updated:** `tests/test_data_scope.py`, whose fake DB now answers the new query.
- **Suite: 511/511** offline tests (`logs/planv2_b6_tests.log`). The frontend build (including `npm run check`) passes.

## 6. Live database: commands for you (not run)

From the repository root. Each command works in any shell, because nothing relies on `<` or `>` redirection.

**1. Fresh dump (standing rule 4), then copy it out and check it:**

```
docker exec ephemeris1-db pg_dump -U ephemeris -d ephemeris -f /tmp/ephemeris_pre011_20261126.sql
docker cp ephemeris1-db:/tmp/ephemeris_pre011_20261126.sql "D:/Downloads/backups/ephemeris_pre011_20261126.sql"
docker exec ephemeris1-db sh -c "wc -c < /tmp/ephemeris_pre011_20261126.sql; grep -c '^CREATE TABLE' /tmp/ephemeris_pre011_20261126.sql; tail -n 3 /tmp/ephemeris_pre011_20261126.sql"
```

Expect: about 460 MB, at least 19 `CREATE TABLE` lines, and the trailer `-- PostgreSQL database dump complete`. Stop if any check fails.

**2. Apply 011:**

```
docker cp db/migrations/011_plan_sweep_runs.sql ephemeris1-db:/tmp/011_plan_sweep_runs.sql
docker exec ephemeris1-db psql -U ephemeris -d ephemeris -v ON_ERROR_STOP=1 -f /tmp/011_plan_sweep_runs.sql
```

**3. Check, then restart the API:**

```
docker exec ephemeris1-db psql -U ephemeris -d ephemeris -A -t -c "SELECT version FROM schema_migrations WHERE version='011'" -c "SELECT to_regclass('public.plan_sweep_runs')" -c "SELECT count(*) FROM plan_sweep_runs"
```

Expect `011`, `plan_sweep_runs`, `0`. After an API restart, finished sweeps are saved.

**Scratch databases**, kept for your review. Drop them when you're done:

```
docker exec ephemeris1-db psql -U ephemeris -d postgres -c "DROP DATABASE ephemeris_scratch_011"
docker exec ephemeris1-db psql -U ephemeris -d postgres -c "DROP DATABASE ephemeris_scratch_010"
```

(`ephemeris_scratch_010` is still there from Step 16.)

## 7. Not changed / open

- **docker-compose:** `docker-compose.yml` still mounts migrations only up to 008 for fresh installs, so 009–011 are missing there. That is unchanged here; adding the mounts is a separate small step, and it only matters for a new empty database.
- **Per-second detail of a saved sweep:** it needs the engine, which is not stored. Re-running the sweep (or the single-liftoff screen) gives it.
- **Old screens:** `plan_screen_results` (V1 screens) is unchanged and still immutable.
