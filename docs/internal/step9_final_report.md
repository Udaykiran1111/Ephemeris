# Step 9 — Final verification report

Date: 2026-11-24 (snapshot 14:01 UTC). Branch `remediation/audit-2026-11`.

## Verification performed
- **Migration 007 on live** (owner-applied): `schema_migrations` 003…007; every table count identical to
  `counts_before_007.json` (alerts 41,048; tle_history 661,963; entities 71,293; audit_log 37,528; …);
  catalogue tier totals identical (only current→stale ageing with time). Trigger check in a rolled-back
  transaction (`tools/db/verify_007_trigger_rollback.sql`): UPDATE, DELETE and TRUNCATE blocked; 0 rows
  after rollback. A real screen saved on live (trajectory `0651c9ae…`, screen 1, CANNOT_SCREEN, 24
  unresolved) and read back by a new API process.
- **Browser** (live DB, headless Chrome, background jobs off): Global (ISS selected), Alerts, Cases,
  Data & AI, Plan (saved screen #1 from live), footer with "Scheduler off (kill switch)". `logs/screenshots/9_*`.
- **Tests and build**: 216/216 offline tests; frontend build OK.
- **Read-only snapshot** (`tools/db/phase2b_snapshot_v2.py`, REPEATABLE READ / READ ONLY):
  19,927 objects with a latest element set (OMM 16,215 / TLE 3,712); ≤ 3 d 18,962; > 14 d 383; 1
  future-dated (NORAD 25989, +7.96 h, inside the 24 h rule); SGP4 non-zero errors 214 (all TLE; codes 1/6
  = decayed-type; youngest failing set 35.9 d); OMM rejections 2 (epoch too far in future); ingestion OK.

## Controlled scheduler (built, OFF) — see docs/internal/scheduler.md
`pipeline/scheduler.py`: `active` every 3 h (≥ 2 h gap), four debris/planet groups and SATCAT daily, one
request per tick, pipeline only, stop on 403/429/5xx (403/429 halt), never touches alerts; kill switch
env `EPHEMERIS_SCHEDULER_ENABLED` + DB flag (migration 008), both off; footer state.
Migration 008: scratch verified; pre-008 dump `ephemeris_pre008_20261124_192655.sql` (18 `CREATE TABLE`,
trailer); live apply refused by the permission classifier → owner to apply.

## Scratch databases (all kept; drop only on owner approval)
| database | size | migrations | made for |
|---|---|---|---|
| ephemeris_scratch_003 | 476 MB | 003…006 | restore of pre-003 dump (Step 3–5 tests) |
| ephemeris_scratch_006 | 490 MB | 003…008 | restore of pre-006 dump; 006/007/008 dry runs; holds one immutable verification trajectory + screens #1, #3 |
| ephemeris_scratch_freshinit | 16 MB | 003, 003b | fresh-install check (Step 3) |
| ephemeris_scratch_freshinit_005 | 16 MB | 003…005 | fresh-install check (Step 4b) |
| ephemeris_scratch_freshinit_006 | 16 MB | 003…008 | fresh-install check (006/007/008) |
Note: `ephemeris_scratch_006`'s `plan_trajectories` rows are immutable by design; only `DROP DATABASE`
removes them. Separate Docker volume `ephemeris_ephemeris_pgdata` (not used by the running container) also
exists; untouched.

## _to_delete/ (gitignored; nothing deleted)
70 files, 7.6 MB: `root/` 9 (incl. `ephemeris_report.zip` 7.4 MB, `run.js`, `server.js`, `tmp_*` probes),
`tmp/` 58 one-off probes/benchmarks (classified REMOVE in `docs/internal/tmp_classification.md`), `step8c/` the
retired scrubber placeholder. Awaiting owner review.

## NO-GO (plainly)
1. **Not an operational conjunction or launch-screening service.** TLE/OMM-based, sampled, no covariance,
   no probability of collision. Labelled "screening, not operational" throughout.
2. **Plan screening cannot reach CLEAR in LEO today**: 24 (550 km) / 72 (3,000 km) unresolved objects whose
   element sets are > 14 d old; for 8 / 42 of them CelesTrak's feeds publish nothing newer. Result is
   CANNOT_SCREEN unless an approach by a current object gives CLOSE_APPROACH.
3. **Catalogue goes STALE at ~12:06 IST on 2026-11-25** (24 h after the last `active` run) unless 008 is
   applied and the scheduler is enabled, or a manual approved fetch runs. A stale catalogue blocks every screen.
4. ~~Plan API is unauthenticated~~ — **resolved after Step 9**: every `/plan` route (16 operations) now
   requires a valid token with at least the analyst role; a missing/invalid token returns 401 with
   `WWW-Authenticate: Bearer` on all 30 protected operations (was 422 for a missing header).
   `/mission` (launch sites, weather, vehicles reference data) and read-only catalogue/status routes remain
   public.
5. **Alert generation has not run since the remediation**: newest alert 2026-10-19; the anomaly/conjunction
   loops (severity-v3 writers, assembly exclusion, decay guard) are tested offline only. `backend/.env`
   now sets `ENABLE_BACKGROUND_JOBS=false` (was `true`), so a normal API start no longer writes alerts.
6. **Maneuver detection is experimental** (no validated precision/recall; capped at Medium).
7. **Legacy vehicle simulator** is parked behind a flag; its `LaunchVisualization` still uses the old,
   mirrored ECI→scene mapping (not fixed; only reachable with the legacy flag).
8. **Migration 008 not on live; scheduler off; Windows task not registered.**
9. Smaller open items: RAG relevance cutoff margin is narrow (0.544 vs 0.572); deprecated `with_tle` /
   `without_tle` aliases still served; one future-dated element set accepted under the 24 h rule; 214
   stale TLEs fail SGP4 (decayed-type) and remain in the catalogue until SATCAT marks them decayed.
