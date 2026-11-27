# Ephemeris remediation — plan and current state

Last updated: 2026-11-24 (Asia/Kolkata), after Step 9; § 5 and § 7 edited 2026-11-26 (object colours, storage trims, leap-second table). Branch: `remediation/audit-2026-11`.
Read this first when resuming. Background audit: `arectretrue/` (read-only evidence).
Per-step evidence: `docs/step3_ingestion_pipeline.md`, `docs/step4_alerts.md`, `docs/step4b_synthetic_alerts.md`, `docs/step5_assistant_not_found.md`, `docs/step6_catalog_counts.md`, `docs/step8a_charts_pdf_labels.md`, `docs/step8b_shell.md`, `docs/step8b2_shell_all_tabs.md`, `docs/step8c_scrubber_plan.md`, `docs/step8c2_satcat_refresh.md`, `docs/step8c3_targeted_fetch.md`, `docs/step8c4_unresolved_objects.md`, `docs/step7_oem_persistence.md`, `docs/scheduler.md`, `docs/step9_final_report.md`, `docs/earth_textures.md`, `docs/tmp_classification.md`.

---

## 1. Decisions made

| Area | Decision |
|---|---|
| Launch screening | **OEM-first.** Customer-supplied CCSDS OEM ephemeris is the primary Plan input. Provided Trajectory V1 is TEME-only; other frames are rejected, not converted, until a validated transform exists. Absolute ephemerides are never time-shifted to other launch times (`CANNOT_SCREEN`). |
| Ingestion | **Staged pipeline** (`pipeline/`): fetch → validate → normalize, one `ingestion_runs` row per stage. Manual, one group per run, ≥ 2 h per group. Never started by the API (`INGESTION_POLLING_ENABLED = False`). |
| Feed | **CelesTrak GP as OMM JSON**, honest User-Agent `Ephemeris/0.3 (...)`. 403 "not updated" = `not_modified`; 404/other 403/5xx = `http_error`; empty and plain-text bodies explicit. Catalogue numbers > 339999 rejected (sgp4 Alpha-5 limit). Element sets > 24 h in the future rejected. |
| Ingestion status | One status OK / DEGRADED / STALE from the `ingestion_runs` ledger only. STALE until the required group `active` has a recorded success < 24 h old with elements < 3 d old. Replaces per-object Catalog Gap alerts. |
| Vehicle simulator | **Parked.** Reference/Custom vehicle code stays behind `VITE_ENABLE_LEGACY_TRAJECTORY_TIERS`; its tmp/ verification scripts are archived. |
| Maneuver detector | **Experimental.** Severity capped at Medium, labelled "Experimental: inclination-change heuristic, not a validated maneuver detector". Threshold unchanged (0.1 deg/day). |
| Severity (`severity-v3`) | Conjunction: **Critical < 1 km, High 1–5 km**; → Medium if either element set > 3 d old at alert time (only element sets fetched before the alert count) or age unknown. Co-orbital proximity: High, with the same stale-data downgrade (v3). Decay: High if perigee < 200 km, else Medium. Maneuver: Medium. Catalog gap: Info. Default views show Critical + High only. |
| Conjunction label | Conjunction-type alerts carry "TLE-based screening, not operational". |
| Same-assembly rule | **Suppressed** (hidden, counted): station-module registry (ISS 25544, 25575, 26400, 26700, 49044, 36086; CSS 48274, 53239, 54216) or co-moving pair (< 1 km and < 1 m/s for the whole 24 h window). |
| Co-deployed rule | **Downgraded to Medium, not suppressed**: same launch (`YYYY-NNN`) and relative speed at closest approach ≤ 10 m/s. Applies to conjunction and co-orbital alerts. |
| Quarantine | Bad element sets are quarantined in `element_set_quarantine`; rows are never modified or deleted. Read paths use view `tle_history_usable`. |
| Future-dated rows | The 43 older future-dated element sets (high-orbit science missions) are left in place; the 24 h cutoff is kept. |
| Legacy dismissed alerts | Script written (`004_data_close_legacy_dismissed.sql`), **not run** (0 rows on live). |
| Synthetic test alerts | Alerts written by test scripts are **suppressed** (`synthetic_test_data`), never deleted or closed. 6 on live (396844, 396846–396850). |

---

## 2. Status of Steps 0–4

| Step | Commit | Summary |
|---|---|---|
| 0 Baseline | `4696e65` | `git init`, `.gitignore`, baseline commit; DB backup moved to `D:\Downloads\backups\`. |
| 1 Stop harm | `41d1baa` | Ingestion polling hard-off; unauthenticated `POST /public/delete-mock` unrouted; demo seeding touches demo rows only; alert PATCH crash fixed; `.dockerignore`. |
| 2 Hygiene | `4c9d3a4` | 218 files classified/moved (tmp/ and root); `tools/run_tests.py`; hard-coded tmp paths removed; `.gitattributes`. |
| 3 Pipeline | `30e88f6` | OMM pipeline + ledger + status; `backend/elements.py` (TLE/OMM); OMM provenance hashing; migrations 003, 003b (applied live); one `active` fetch (13,396 rows); CXO row 732568 quarantined; compose wiring. |
| 4 Alerts | `a0cb19f` | Severity v2, same-assembly suppression, co-deployed downgrade, acknowledge/close API, ingestion-status endpoint, JWT_SECRET guard, frontend alerts panel; migration 004 + re-rate applied live. Default view 41,048 → 50. |
| 4b Co-orbital + synthetic | *(this commit; see `git log`)* | Cause of IMAGE/KUIPER 3.42 km found (test script inserted synthetic alerts); migration 005 + suppression of 6 synthetic alerts; severity-v3 re-rate. Default view 50 → 48. Compose mounts 004/005. |
| 5 Assistant not found | *(this commit; see `git log`)* | Grounding contract for all answer paths (NOT_FOUND when nothing is retrieved, citations otherwise); hard-coded narratives removed; RAG cutoff 0.55; alerts tool uses default view. No DB changes. |
| 6 Catalogue counts | *(this commit; see `git log`)* | `backend/catalog_stats.py` + `GET /catalog/counts`; summary endpoint, situation PDF, Explore, Dashboard derived from it; Globe count labelled as plotted; fake INGEST log time removed. No DB changes. |
| 6b Field rename | *(see `git log`)* | `with_current_elements`/`without_current_elements` (old names deprecated aliases); second approved fetch. |
| 8a Charts, PDF, labels, footer | `22dec54` | Object charts rebuilt (time axis, small multiples, honest window); alerts PDF rebuilt (summary/charts first, capped tables, banner, appendix, methods footer); honest footer. Screenshots in `logs/screenshots/`. |
| 8b Shell + Global tab | `dc39f56` | Full-bleed NASA day/night globe, centred tab bar, Objects panel, icon rail + side panel, scrubber placeholder; ECI mirror bug fixed; PDF page-break/label/legend fixes; Intel shows only records that name the object. Other tabs keep the old layout pending review. |
| 8b-2 Shell on all tabs | `aab8802`, `343be38` | Dimmed globe + glass panels on Alerts/Cases/Data & AI/Plan; scrolling fixed; incident source URLs (or "no source recorded"); decay guard for perigee < 0 km. Migration 006 applied to live; alerts 403425, 396857, 396858 suppressed as `invalid_elements` (pre-006 dump verified). Compose: DB on 127.0.0.1 (container recreate pending). |
| 8c Time scrubber + OEM-first Plan | `43a2abc` | `at=` on positions (±48 h, 60-s buckets, LRU cache), throttled scrubber; provided-trajectory screen locked to reference epoch with freshness check first; OEM slot disabled; simulator parked. DB container recreated on 127.0.0.1 (counts identical). Finding: LEO screens CANNOT_SCREEN due to 122 stale in-band objects (SATCAT not refreshed). |
| 8c-2 SATCAT decay refresh | `0446b05` | One approved SATCAT request via the pipeline (decay_date only): +125 decayed, 1 corrected. Screens still CANNOT_SCREEN: 25 (550 km) / 77 (3,000 km) in-band objects with element sets > 14 d (debris, rocket bodies, inactive payloads not in the `active` feed). 14-day rule unchanged; nothing excluded. Awaiting owner decision. |
| 8c-3 Targeted group fetch | `5f9044c` | 4 approved requests (fengyun-1c, cosmos-2251, iridium-33 debris; planet): +1,645 element sets. Status claims freshness from required groups only. Blockers 25→24 (550 km), 77→72 (3,000 km); still CANNOT_SCREEN — CelesTrak itself publishes no newer element sets for them. Owner chose option 2 (8c-4). |
| 8c-4 Screened with N unresolved | `9ea7b0b` | Verdict order CLOSE_APPROACH (resolved objects) → CANNOT_SCREEN (any unresolved) → CLEAR (none unresolved). Stale objects screened, approaches listed as low confidence only. Banner "Cannot be CLEAR: N … M …" + expandable unresolved list. 14-day rule unchanged; nothing excluded. Live: 550 km 24/8, 3,000 km 72/42. |
| 7 OEM + persistence | `8786215` (007 applied on live by owner, verified in Step 9) | OEM (KVN) parser/validator (EARTH/TEME/UTC, one segment), `/plan/oem/validate`, immutable `plan_trajectories` (SHA-256, trigger blocks UPDATE/DELETE/TRUNCATE), persisted `plan_screen_results` with catalogue snapshot; Plan tab OEM upload + saved screens; maneuver relabelled experimental in Docs/Home. Migration 007 verified on scratch + pre-007 dump taken; **live apply pending** (refused by the permission classifier — owner to run or allow). |
| Scheduler (built, off) + 9 Final verification | `214b784` | Controlled scheduler (`pipeline/scheduler.py`, migration 008, footer state) — both kill switches off, 008 pending on live. 007 verified on live (counts, rolled-back trigger test, screen saved/read back after restart). Five-tab browser check, 216/216 tests, build, read-only snapshot. NO-GO list in `docs/step9_final_report.md`. Scratch DBs and `_to_delete/` await owner decision. |
| Post-9 hardening | `bce8111`, `9bccaab` | `/plan` router requires analyst token (16 operations); `get_current_user` returns 401 + `WWW-Authenticate: Bearer` for a missing header (was 422) on all 30 protected operations; frontend plan requests send the token; `backend/.env` `ENABLE_BACKGROUND_JOBS` true → false (not committed; gitignored). |
| Scheduler recovery | `1725d14` | First live tick (2026-11-24 22:32 IST) killed during the DB write (0xC000013A); nothing stored; ledger row 24 left `running`. Added guarded stuck-run recovery (30 min → failed), completion-aware next-due (incomplete runs retry after 2 h), unbuffered tick log, non-interactive S4U task script. Scheduler PAUSED (enabled=false); row 24 not yet recovered; task not yet re-registered. |
| 11 Speed + alerts honesty | *(this commit; see `git log`)* | Positions cache warmed at startup (active 3.5 s, in_orbit 3.9 s); identical concurrent position requests share one computation; /public/apod, /public/space-news 3 s total deadline + last-good cache + clean fallback (no placeholder content); /launches/upcoming 3 s query timeout + fallback. Alerts tab banner + footer note when risk monitors produced nothing for > 48 h (newest monitor alert 2026-10-19; retired catalog_gap and synthetic rows excluded); range selector 14 d / 90 d / all. Background jobs stay off. |
| 12 Landing page | *(this commit; see `git log`)* | New Home: transparent top bar, full-viewport hero with our own live globe (real positions from the new `/entities/positions/compact`, 113 KB gzip for 16,585 objects, every 30 s only while visible; slow rotation off under reduced motion), NASA Blue/Black Marble textures 1k→4k (8k on large high-DPI screens), scroll-snap sections: live numbers, next launches (hidden when empty; currently empty), headlines without images, NASA APOD (public-domain images on apod.nasa.gov only; currently hidden because the API returns the NASA logo), is / is-not panel, request access. All Unsplash photos removed (including the booster-landing hero and the Login background). API gzip; routes split into chunks (landing entry 181 KB gzip). `docs/image_credits.md`, `docs/perf_budget.md`, `tests/test_landing_budget.py`. Screenshots `logs/screenshots/12_*`. 231/231 tests. |
| 13 Catalogue breakdown + assistant retrieval | *(this commit; see `git log`)* | Read-only breakdown of 71,294 entities (`docs/step13_catalog_breakdown.md`): 35,826 decayed, 19,647 in orbit and usable (all propagate; 117 older than 14 d), 15,821 in orbit with no element set ever (14,854 not in any group we fetch, 592 USA-n, 201 NORAD > 99,999, 112 not in Earth orbit and 62 SATCAT no-elements from the partial cache). Assistant: 5 documents indexed, case notes never indexed; offline evaluation (25 + 14 held-out questions, no LLM call) before 16/25 and 7/14, after 25/25 and 13/14 (`docs/step13_rag_eval.md`); hybrid acceptance (specific names/numbers must appear; strict 0.55, loose 0.75 with shared terms), NORAD/bare-number and exact-name object matching. |
| 14 SATCAT status prep, plan line, aliases, LLM check, cleanup | *(this commit; see `git log`)* | SATCAT request NOT made (queued for 19:05 UTC; the waiting shell was stopped for low memory). Ready and scratch-tested: `--keep-raw`, migration 009 (not live), UPDATE-only status loader, gap report. Plan screens now state the objects not screened because no element set exists (15,821 live) in the API and UI. Alias table (13 entries): main 25/25, holdout v2 13/14. Gemini run: 39/40 calls, 24 lost to 429, 7 questions compared, 1 difference (H01 kosmos spelling, fixed offline-side). Scratch DBs dropped, `_to_delete/` removed, report zip moved to backups. Scheduler enabled, not halted. `docs/step14_report.md`. |
| 15 Space-Track offline build | *(this commit; see `git log`)* | Plan revised with the owner-supplied User Agreement and API Use Guidelines (`docs/step14_spacetrack_plan.md`): transfer clause means Space-Track-derived data is owner-only (private-data boundary, Oracle rule, warning wording designed, not built). Built offline: `pipeline/spacetrack_client.py` (redaction, UTC 10-20/40-50 + hourly guard, documented `epoch>now-10` query, halt rules, kill switch) and `pipeline/spacetrack_gp.py` (merge counters); 20 mocked-transport tests. No request to Space-Track. One approved CelesTrak group-list page request (ledger 83): no listed group covers the 14,854 (only the three debris groups we already fetch). Scheduler: unreachable DB now ends the tick with one line, exit 3. |
| 16 Space-Track dry run, private-data boundary, SATCAT raw | *(this commit; see `git log`)* | ISS dry run at 07:10 UTC (ledger 84-85; Space-Track epoch 18.6 h newer than ours; no element write; no credential in ledger/logs). Private-data boundary built (`backend/data_scope.py`: shared/owner scopes, `__ELEMENTS__` token + scoped connections on every element read, lint test, scope-keyed position caches, owner-only Plan screens 404 for others, export guard, startup refusal + Oracle rule); migration 010 scratch-tested (fixed: `tle_history_usable` column list frozen by `SELECT t.*`), not applied. Scheduler SATCAT keeps the raw file (newest 3). Fresh dump `ephemeris_pre009_20261126.sql`; 009 not applied. Object panel: 'deselect' + 'no open alerts (monitors off)'. Assistant: incident-only answers start 'The records I have match these:'. CelesTrak per-launch plan (15 launches, 4,225 objects) awaiting approval. 338 tests. |
| Plan V2 B1–B8, radius-v3 | `3466f3a` and earlier (see `git log`) | Sliding-window Plan (`docs/plan_v2_design.md`, B1–B8 reports, `docs/plan_v2_radius_v3_report.md`). Migration 011 (`plan_sweep_runs`) applied on live 2026-11-26 19:16 UTC. |
| Plan V2 B9 end-to-end (read-only) | *(this commit; see `git log`)* | `tools/plan_v2/e2e_live_readonly.py` on live, synthetic 550 km ascent, 2026-11-27 00:00–02:00 UTC, through the real `/plan` router with every connection `default_transaction_read_only = on`: 36/36 checks. Sweep 24.3 s, CANNOT_SCREEN (6,652 CLOSE_APPROACH / 549 CANNOT_SCREEN / 0 CLEAR seconds, 46 blocked intervals, 12,043 unresolved); save-on-finish refused by the server; single-screen oracle, direct-engine parity and isolation (404) checks pass; writable-table counts unchanged; `seed_ops` never imported. Found: sweep row id 1 already on live (08:17 UTC, from the uncommitted draft `tools/plan_v2/e2e_live.py`), left untouched. `docs/plan_v2_b9_report.md`. 511 tests. |
| 17 CelesTrak per-launch fetch (first tick) | *(this commit; see `git log`)* | Owner GO 2026-11-27. 15 launch jobs in the scheduler (`gp.php?INTDES=<yyyy-nnn>&FORMAT=json`, ledger `intdes:<yyyy-nnn>`, shared `celestrak` source; 1999-025 last; 72 h re-fetch; any 403/429 halts everything; 2-h pause for all launches after a failure; only when no other job is due; own kill switch `EPHEMERIS_SCHEDULER_LAUNCHES`, **not set** in `backend/.env`). Dry run (mocked transport, read-only DB) matched the Step 16 list. One live tick (`--once --launches-only`, 13:40 UTC): 2022-151, HTTP 200, 610 valid, 609 inserted (ledger 118–120); of the 14,854, 1 → 610 with a shared set. No schema change. Finding: TLS verification refused a self-signed chain twice on the hotspot (ledger 76, 114). Remaining 14 launches await the owner switch. `docs/step17_launch_fetch.md`. 530 tests. Owner set `EPHEMERIS_SCHEDULER_LAUNCHES=true` in `backend/.env` at 13:55 UTC (one launch per tick from then on). |
| UI Batch 1 | *(this commit; see `git log`)* | Frontend only (§ 7 Font, Object colours, Panels + pure black). Self-hosted Inter (`@fontsource-variable/inter`, OFL; Google Fonts import removed; files in our own `dist/assets`); owner stack; tabular numbers on counts, clock and scrubber. `#000` page/app/landing/globe surround (Plan strip canvas already black). One colour source `src/lib/objectColors.ts` (payload white, debris `#ff8fab`, rocket body `#6cb4ff`) used by globe, hero and Objects panel; stale Tailwind palette removed; dark ring behind white dots; legend text. Severity palette unchanged. Panels: black glass, hairline (0.5 px on high-DPI), blur 10 px. `tests/test_ui_object_colors.py` (11). Perf budget passes (entry 182.6 KB, CSS 13.2 KB gzip). Screenshots via read-only API + headless Chrome, localhost only. Findings: reads write `audit_log` rows; `orbit_details` fetches CelesTrak SATCAT with a spoofed UA. `docs/ui_batch1_report.md`. 541 tests. |
| Part A fixes (audit, no outbound call, API base) | *(this commit; see `git log`)* | **Audit:** plain reads write no `audit_log` row (positions bulk/compact, entity list/detail/history, orbit details, alert and case lists); rows kept for sign-ins, alert acknowledge/close, cases, and now added for Plan uploads, screens (V1 stored and unstored), V2 sweep/screen start, save on finish and cancel, and every export (Plan PDFs, saved-sweep JSON, reports). **No outbound call from the API:** `/orbit_details` reads SATCAT from `satcat_staging` only (missing fields "not available"; RCS is never available, our SATCAT copy has none); the spoofed-UA fetch, the unrouted debug fetch and the dead in-process legacy loops in `backend/main.py` are removed. **API base:** `frontend/src/lib/apiBase.ts`, relative `/api` by default (dev proxy and `vite preview`), `VITE_API_URL` a local-dev override; the local `frontend/.env` moved to `frontend/.env.development.local` (git-ignored) so builds no longer bake in localhost. Footer wording "an absence of alerts does not mean there is no risk"; `start_sweep_v2` docstring; `docs/scheduler.md` launch feeds; root `README.md`. Tests `tests/test_audit_and_outbound.py`, `tests/test_frontend_api_base.py`. Draft `tools/plan_v2/e2e_live.py` moved to `_to_delete/tools_plan_v2/`. |
| UI Batches 2 and 3 | *(this commit; see `git log`)* | Frontend only (`docs/ui_batch23_report.md`). Search first in the Objects panel; filter chips All / Active / Debris / Rocket bodies (counts and definitions from `/catalog/counts`; type chips filtered server-side), Constellations shown disabled (no definition yet); freshness chips Fresh < 3 d vs Stale / none (counts only); object inspector with element-set epoch, age and source; scrubber play/pause and 1x/10x/100x, ticks only from real alerts, saved screens and sweeps; rail tooltips with shortcuts (O A I P D, Esc); "inside screening radius" alert pills; Data-sources panel (ledger freshness, attribution, "Not for safety-of-life use.", Space-Track only for the owner scope). Rim glow already present, budget passes. Tests `tests/test_ui_batch23.py`; screenshots `logs/screenshots/ui23_*`. |

Live database state: migrations `003, 003b, 004, 005`; 41,048 alerts on `severity-v3` (default view 48); ingestion status OK
after the 2026-11-23 `active` fetch (it becomes STALE after 24 h without a new recorded success).
Tests: 149/149 offline; frontend build passes.

Backups (outside the repo, never delete): `D:\Downloads\backups\`
- `ephemeris_backup.sql` (pre-remediation, moved in Step 0)
- `ephemeris_pre003_20261123T1923Z.sql`
- `ephemeris_pre004_20261123T2019Z.sql`
- `ephemeris_pre005_20261124T0603Z.sql`

---

## 3. Remaining steps (in this order)

| Step | Scope |
|---|---|
| ~~4b~~ | Done (see Step 4b above). |
| ~~5~~ Done — assistant "not found" | Remove hard-coded narratives from `_ask_mock`; relevance cutoff in `rag.retrieve_similar`; short-circuit to "Not found in Ephemeris records" when every tool result is empty; cite retrieved document ids; fix `"iss" in q` substring matching. Tests for empty corpus, no invented text, citations. |
| ~~6~~ Done — single source for catalog counts | `backend/catalog_stats.py` with defined tiers (total, in-orbit, active payloads, with current elements, plottable) + `as_of`; used by stats endpoint, both PDFs, assistant, Dashboard, Explore (currently capped at 5,000), Globe via one `useCatalogCounts` hook. Remove the fabricated "INGEST now−5 min" system-log line. |
| **8** Split by owner: ~~8a~~ ~~8b~~ ~~8b-2~~ ~~8c~~ (incl. 8c-2 … 8c-4) done; Step 7 done; Step 9 done (pending owner decisions: 008, scheduler, scratch DBs, _to_delete) · **8c** time scrubber (`at=`, ±48 h, time-bucket cache, ~1 req/s) + OEM-first Plan tab (CLEAR = "no qualifying encounter in the available catalogue at this sampling resolution"; OEM upload slot visibly disabled). Stop for review after each. | **Wait for the owner's design reference in `design_ref/`** — use it for layout patterns only (no branding, no copied assets). Load the dataviz skill first. Alerts PDF: ingestion-status banner, Critical/High counts, tables by rule (miss distance, TCA, data age, ack/close), experimental appendix, methods/limitations footer. Replace ratio-based "severity distribution" chart; redesign JourneyPanel / TrajectoryOverlayChart / Dashboard charts. |
| **7** OEM-first Plan | CCSDS OEM (KVN) parser/validator (`backend/plan/oem.py`), `POST /plan/oem/validate`, immutable trajectory storage with hash, screens persisted in DB (not process memory). Relabel maneuver detector as experimental in Docs/Home copy (Docs still says "inclination or RAAN"). |
| **9** Final verification *(proposed; scope to be confirmed by owner)* | View the frontend in a browser; full offline suite + build; read-only v2 snapshot; drop scratch databases after approval; review `_to_delete/` with owner; final report. |

---

## 4. Standing rules

1. **Never delete.** Move unwanted files to `_to_delete/` (gitignored, kept on disk). Database rows are never deleted; use quarantine/suppression.
2. **Never run `tmp/` scripts** (now in `archive/` and `_to_delete/`); `archive/tmp_2026/DESTRUCTIVE_do_not_run/` especially.
3. **Show migration SQL and wait for approval** before touching the live database. Test on a scratch restore first.
4. **Fresh `pg_dump`** to `D:\Downloads\backups\` before each live migration; verify size, `CREATE TABLE` present, and the "dump complete" trailer. Stop if any check fails.
5. **Secret scan before each commit**: no `.env` values (incl. JWT_SECRET, API keys), no key patterns, no DB URL other than the compose dev URL. Stage explicit paths; never `git add -A`.
6. **`ENABLE_BACKGROUND_JOBS=false`** for any test/API run (`backend/.env` sets it to `true`, which starts alert-writing loops).
7. **No live CelesTrak requests** except single fetches explicitly approved by the owner; tests mock 403/404/empty.
8. **One commit per step**, after tests and the frontend build pass.
9. Live data writes (backfills, re-rates, quarantines) are dry-run first, scratch second, live only after approval.

---

## 5. Open items

| Item | Detail |
|---|---|
| ~~IMAGE / KUIPER-00502 3.42 km~~ | **Resolved:** synthetic rows from `test_forced_correlation.py`; suppressed (see `docs/step4b_synthetic_alerts.md`). |
| ~~Co-orbital severity-v3~~ | **Done** (live). |
| Frontend not viewed in a browser | Alerts panel verified by build and API smoke test against scratch only. |
| ~~Scratch databases~~ | **Dropped** in Step 14 with owner approval (only `ephemeris` and `postgres` remain). |
| Minor | Missing `Authorization` header returns 422 rather than 401 (pre-existing). The obsolete `version:` key in `docker-compose.yml` triggers a warning. |
| Space-Track integration | **Offline parts built (Step 15); live use awaiting approval:** `docs/step14_spacetrack_plan.md`. No request to space-track.org until the official rules have been read (owner pastes them, or approves one unauthenticated GET) and the tiny ISS query is approved. |
| ~~Parked: filter chips~~ | **Done** (UI Batches 2–3) except Constellations: needs a constellation definition and count in `/catalog/counts` (backend). |
| Parked: breakup-event replay | Time slider over the Fengyun-1C, Cosmos 2251 and Iridium 33 debris groups we already fetch; labelled **"reconstruction"** (fragments back-propagated from today's element sets, not observed positions at the time). |
| Parked: "fragment of …" popup | Clicking a debris object shows its parent event/object (from the debris group and international designator). |
| ~~Parked: data-sources panel~~ | **Done** (UI Batches 2–3): rail tool D. |
| Parked: storage trims (migration 012, not urgent) | Measured 2026-11-26 (read-only): in all 73,453 OMM rows, `tle_history.raw_payload` is byte-identical to `omm` (545 bytes each, about 44 % of a new row's 1,246 bytes). `idx_tle_entity_epoch (entity_id, epoch DESC)` duplicates the unique `tle_history_entity_id_epoch_key (entity_id, epoch)` (31 MB vs 32 MB; a btree is readable in both directions). Plan for migration 012, with options: (a) stop writing `raw_payload` for new OMM rows (the column is NOT NULL today, so either make it nullable or store `'{}'`), keeping the provenance hash so the original bytes stay verifiable; (b) drop the duplicate index after checking the query plans that use it; (c) leave existing rows untouched (rows are never modified). SQL shown first, scratch-tested, dump before any live apply. Cuts the projected 12-month growth (9–16 GB) by about 40 %. |
| Leap-second table expires 2027-06-28 | `backend/plan/frames.py` (`TAI_UTC_STEPS`, `LEAP_TABLE_EXPIRES`) comes from IERS `Leap_Second.dat`, which expires on 28 June 2027. After that, V2 conversions for later windows are refused. Update it from the next IERS Bulletin C before then. This is a code change; fetching the bulletin is a network request and needs approval. |
| Per-launch fetch: 14 launches left | 2024-140 … 1974-089, then 1999-025 (`docs/step17_launch_fetch.md` § 7). Enable with `EPHEMERIS_SCHEDULER_LAUNCHES=true` in `backend/.env` (one launch per 30-min tick) or run single ticks with `--once --launches-only`. |
| TLS interception on the hotspot | Self-signed chain for celestrak.org seen twice (ledger 76, 114); verification refused it. Never disable verification; if it recurs often, fetch from another network. |
| ~~Audit rows on every read~~ | **Resolved** (Part A, 2026-11-28): reads write nothing; writes, sign-ins and exports keep their rows. |
| ~~Spoofed-UA CelesTrak call in the API~~ | **Resolved** (Part A): `/orbit_details` reads `satcat_staging` only; a test fails if any module in `backend/` names celestrak.org, a browser User-Agent or the legacy `ingestion/` fetchers. The legacy `ingestion/` package itself still carries a browser User-Agent but is not imported by the API or the pipeline fetchers. |
| Parked: live position refresh | Refresh positions on a timer while the view is visible (Landing already does 30 s; extend to the Global tab), within the perf budget. |

---

## 6. Model plan

Remaining steps (8, 7, 9) run on **Opus**.

---

## 7. UI polish backlog (parked, after Space-Track data)

**Done in UI Batch 1 (2026-11-27, `docs/ui_batch1_report.md`): Font, Object colours (all sub-rows), Panels, plus pure-black backgrounds. Done in UI Batches 2 and 3 (2026-11-28, `docs/ui_batch23_report.md`): Left panel, Freshness chips (counts; globe filter needs the epoch per position), Object inspector, Scrubber, Tool rail, Scrubber event ticks, Alert pill wording, Globe rim glow (already present; far-side dimming not added).** Open: Constellations chip (needs a definition in `/catalog/counts`) and per-object freshness filtering (needs the element-set epoch in the positions response), both backend changes. These come after the Space-Track data work (`docs/step14_spacetrack_plan.md`) and stay within `docs/perf_budget.md`.

| Item | Detail |
|---|---|
| Font | Use **Inter**, self-hosted (font files served from our own origin; no Google Fonts or other external request). Stack: `-apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, "Segoe UI", sans-serif`. **Do not bundle or serve Apple's San Francisco** (licence): it appears only as a name in the stack, used when the visitor's own system has it. Apply to the app UI, the landing page and saved Plan reports. Use tabular numbers (`font-variant-numeric: tabular-nums`) for counts, the clock and the scrubber. |
| Left panel | Search box at the top of the left panel. |
| Freshness filter chips | Fresh (element set < 3 d) vs stale / none. Same definitions as `/catalog/counts`. |
| Object inspector | A drawer showing the selected object, including the age of its element-set epoch. |
| Scrubber | Play/pause button, and speeds 1x / 10x / 100x. |
| Panels | Hairline borders and a light blur behind panels. |
| Tool rail | Tooltips that show each tool's keyboard shortcut. |
| Object colours | **Payloads white, debris red (coral), rocket bodies blue** (replaces blue / amber / grey; owner decision 2026-11-26). Proposed values, to be confirmed on the rendered globe: payload `#ffffff`, debris coral `#ff8fab`, rocket body `#6cb4ff`. Constraints: |
| … debris red ≠ severity red | The debris coral must be a distinct coral tone, **never the alert-severity red**. Severity keeps its own palette (today critical `#e66767`, high `#ec835a` in `SidePanel.tsx`), its own icons and its hatch pattern, and is never reused for object types. Measured (CIELAB ΔE76): `#ff8fab` is ΔE 24 from critical and 37 from high. Rejected: `#ff8a80` (classic coral) at ΔE 12 from critical, too close. Re-check if either palette changes. |
| … colour never the only cue | Every object-type colour comes with a legend entry, an icon or text (Objects panel rows, tooltips, selected-object header). |
| … white on the day side | White dots get a faint dark outline or glow (for example a 1 px rgba(0,0,0,0.6) ring) so they stay visible over clouds and ice on the day side. Check on the 4k/8k day texture over Antarctica and a cloud band. |
| … one source for the colours | The globe, the legend and the Objects panel dots use the same constants, so they always match. A test or lint should fail if they diverge. |
| … contrast on pure black | Measured against `#000000` (WCAG relative-luminance ratio): white 21:1, `#ff8fab` 9.8:1, `#6cb4ff` 9.6:1. All above 7:1. Re-measure with the final values and on the night-side texture. |
| Globe | Atmosphere rim glow and far-side dimming, **only if `docs/perf_budget.md` still passes** with them on. |
| Scrubber event ticks | Ticks only for real saved screens and real alerts; no placeholder or demo ticks. |
| Alert pill wording | Never show a collision probability. Use "inside screening radius". |
| Skipped on purpose | Cmd+K command palette, measure-distance tool, VR, pass predictions, Pc values. Do not build these. |
