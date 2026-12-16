# Step 3 — Staged OMM ingestion pipeline (evidence record)

Date: 2026-11-24 (Asia/Kolkata); live actions 2026-11-23 UTC.

## What changed
- `pipeline/`: manual staged pipeline fetch → validate → normalize, one `ingestion_runs` row per stage.
  CelesTrak GP data as OMM JSON, honest User-Agent `Ephemeris/0.3 (...)`, ≥ 2 h per group,
  403 "not updated" = `not_modified`, other 403/404/5xx = `http_error`, empty/plain-text bodies explicit.
  The API never starts it (`backend/main.py: INGESTION_POLLING_ENABLED = False`).
- `pipeline/status.py`: single ingestion status OK / DEGRADED / STALE, read only from `ingestion_runs`.
  STALE until the required group (`active`) has a recorded success < 24 h old with elements < 3 days old.
- `backend/elements.py`: one place that builds SGP4 from TLE lines or OMM JSON; all consumers use it.
  Catalogue numbers > 339999 are rejected explicitly (sgp4 Alpha-5 limit).
- Maneuver provenance: OMM rows (NULL lines) hash canonical OMM JSON (`ephemeris-omm-json-v1`);
  TLE hashes unchanged.
- Quarantine: `element_set_quarantine` + view `tle_history_usable`; app read paths use the view.
  Rows are never modified or deleted (FK `ON DELETE RESTRICT`).
- RAG: `HF_HUB_OFFLINE=1` set automatically when the embedding model is fully cached.
- `docker-compose.yml`: 002, 003, 003b schema migrations run on fresh volumes only.
- Unrouted: `GET /entities/debug/db-check` (fetched CelesTrak on every request).

## Live sequence (all verified)
1. Fresh dump `D:\Downloads\backups\ephemeris_pre003_20261123T1923Z.sql` (380,480,338 B, 13 CREATE TABLE,
   "dump complete" trailer, sha256 a3e2d69b…74e0).
2. Restored to `ephemeris_scratch_003` (0 errors, counts identical); 003 apply/re-apply/rollback/re-apply;
   `tools/db/verify_migration_003.py` 16/16 PASS on a fresh restore.
3. 003 applied to live (0.55 s). 637,965 rows → `TLE`, no NULL lines.
4. One manual fetch `python -m pipeline.run --group active`: HTTP 200, 16,904 records,
   16,903 valid, 1 rejected (NORAD 25989 `epoch_too_far_in_future`), 13,396 rows inserted.
5. 003b + guarded quarantine of tle_history 732568 (CXO, epoch 19.4 h after fetch), tested on scratch first.

## Read-only v2 snapshot after quarantine (`tools/db/phase2b_snapshot_v2.py`)
| | 2026-11-18 (v1) | after Step 3 |
|---|---:|---:|
| latest element sets | 18,841 | 19,925 (13,236 OMM / 6,689 TLE) |
| fresh ≤ 1 d / ≤ 3 d / ≤ 14 d | 0 / 0 / 0 | 13,312 / 19,040 / 19,543 |
| stale > 14 d | 18,841 | 382 |
| SGP4 non-zero | 356 | 213 (all TLE ≥ 35 d old; 0 OMM) |
| ingestion status | — | OK |

Decisions recorded: the 43 older future-dated rows (CXO, XMM-Newton, TESS, SMILE; consistent with
predicted element sets for high orbits) are left in place; the 24 h future-epoch cutoff is kept.
Scratch databases `ephemeris_scratch_003` and `ephemeris_scratch_freshinit` are kept.
