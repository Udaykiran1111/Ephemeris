# tmp/ and root-script classification (static review only; nothing was executed)

Generated 2026-11-24. KEEP = promote into tests/ or data/. ARCHIVE = move to docs/internal/archive/tmp_2026/ as historical evidence. REMOVE = move to _to_delete/ (never deleted).
DESTRUCTIVE = can write to or delete from the live DB, or start FastAPI background jobs. Never run these.

Applied in remediation Step 2 (2026-11-24). Every move is listed in `docs/internal/moves_step2.tsv`. Nothing was deleted or executed.

Destinations: KEEP → `data/cache/` or `tests/`; ARCHIVE → `docs/internal/archive/tmp_2026/`; ARCHIVE ⚠DESTRUCTIVE → `docs/internal/archive/tmp_2026/DESTRUCTIVE_do_not_run/`; REMOVE → `_to_delete/tmp/` (gitignored, kept on disk).

## tmp/ (170 files)

| File | Bytes | Class | Static signals | Note |
|---|---:|---|---|---|
| `__pycache__` | 0 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `async_satcat_migration.py` | 4901 | ARCHIVE ⚠DESTRUCTIVE | DB NET  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `async_satcat_migration_logged.py` | 4766 | REMOVE | DB NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `audit_assistant_flow.py` | 2266 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `audit_plan_pillar.py` | 7854 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `benchmark_propagation.py` | 1178 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `blank_status_payload_results.txt` | 676 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `build_out.txt` | 584 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `check_db_after_ingest.py` | 645 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `check_db_port.py` | 876 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `check_db_tables.py` | 1597 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `check_entities_v2.py` | 1641 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `check_headroom.py` | 4842 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `check_norad_30140.py` | 599 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `check_schemas.py` | 1445 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `clean_and_verify_outliers.py` | 1548 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `cleanup_test_alerts.py` | 1093 | ARCHIVE ⚠DESTRUCTIVE | WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `curl_probe_out.json` | 133 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `curl_probe_out2.json` | 1301 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `db_diagnostic.py` | 2825 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `db_query.py` | 1171 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `debug_db_investigation.py` | 4519 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `debug_exec.py` | 1141 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `debug_pslv_guidance.py` | 1747 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `debug_satcat_db.py` | 3973 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE NET  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `diagnose_groq_multiturn.py` | 4933 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `diagnose_physics.py` | 3890 | ARCHIVE ⚠DESTRUCTIVE | WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `direct_sql_reclassify.py` | 2141 | ARCHIVE ⚠DESTRUCTIVE | DB  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `exec_probe.ps1` | 146 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `exec_sync_psql.py` | 802 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `execute_evidence_gathering.py` | 5291 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `execute_migration.py` | 2568 | ARCHIVE ⚠DESTRUCTIVE | DB  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `fast_db_check.py` | 1596 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `fast_test.py` | 2829 | ARCHIVE | NET  | Historical evidence or one-off investigation. |
| `fast_v2_migration.py` | 3722 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `fetch_pub_satcat.py` | 1587 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `fetch_satcat_test.py` | 4047 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `find_active_pg.py` | 485 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `fix_tle_coverage_and_overlap.py` | 3361 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `gen_pdf.py` | 2936 | ARCHIVE | — | Historical evidence or one-off investigation. |
| `get_all_evidence_clean.py` | 2189 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `get_counts.py` | 381 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `get_evidence_direct.py` | 4818 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `inspect_db_names.py` | 1620 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `inspect_entities_sources.py` | 2507 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `inspect_schema.py` | 650 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `investigate_positions_gaps.py` | 5465 | ARCHIVE | — | Historical evidence or one-off investigation. |
| `investigate_starlink35202.py` | 2644 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `measure_fetch_times.py` | 739 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `measure_propagation_pure.py` | 1082 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `mission_report_test.pdf` | 4041 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `monitor_15min_stagger.py` | 1753 | ARCHIVE ⚠DESTRUCTIVE | STARTS_APP  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `positions_gap_investigation.txt` | 3620 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `psycopg_v2.py` | 4358 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `query_ground_truth.py` | 2355 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `query_to_file.py` | 2053 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `quick_query.py` | 1922 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `reclassify_live_db.py` | 2343 | ARCHIVE ⚠DESTRUCTIVE | DB  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `render_pdfs.py` | 2564 | ARCHIVE | — | Historical evidence or one-off investigation. |
| `run_all_direct.py` | 2254 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `run_all_tests.py` | 1287 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `run_build.js` | 562 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_direct_sync.py` | 1134 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `run_fast_curl.py` | 3077 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_fast_eval.py` | 3411 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `run_fast_gen.py` | 130 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_fetch.ps1` | 592 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_fetch_fast.ps1` | 355 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_fresh_plan_test.py` | 2517 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `run_full_adversarial_eval.py` | 8743 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `run_psql_migration.py` | 2736 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `run_query.ps1` | 491 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_real_db_check.py` | 3957 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_real_scan.py` | 2811 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `run_task1_now.py` | 2930 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `run_task3_live_update.py` | 6045 | ARCHIVE ⚠DESTRUCTIVE | DB  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `run_task3_migration_and_staging.py` | 6444 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `run_task4_ingestion_and_tle_check.py` | 7702 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `run_task5_real_execution.py` | 3264 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `run_test.js` | 598 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `satcat_bulk_cache.csv` | 1277952 | KEEP | — | Runtime dependency: ingestion/satcat_bulk.py hard-codes this path as its offline fallback. Relocate to data/cache/ in the same commit that changes the path; never move it on its own. |
| `sync_check.py` | 907 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `sync_evidence.py` | 987 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `task1_direct.py` | 2361 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `task1_final.py` | 2949 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `task1_httpx.py` | 3300 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `task1_probe_direct.py` | 2875 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `task1_proof.py` | 4344 | ARCHIVE | NET  | Historical evidence or one-off investigation. |
| `task1_proof_out.txt` | 1908 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `task1_verify_endpoints.py` | 4582 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `task2_standalone_out.json` | 2285 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `task3_comparison_results.txt` | 1583 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `task3_live_update_results.txt` | 2530 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `task4_ingestion_results.txt` | 2267 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `task5_manual_execution_results.txt` | 751 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `task6_api_filtering_results.txt` | 1739 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `test_actual_groq_flow.py` | 3683 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `test_alert_report.pdf` | 650489 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `test_all_celestrak_urls.py` | 1634 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_api_filtering.py` | 3251 | ARCHIVE | NET  | Historical evidence or one-off investigation. |
| `test_async_probe.py` | 1370 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_async_probe_fast.py` | 1532 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_blank_status_payloads.py` | 2606 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `test_cache_timing.py` | 1201 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_case_5_report.pdf` | 6142 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `test_case_report.py` | 893 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `test_celestrak_satcat.py` | 1759 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_conjunction_before_after.py` | 1964 | ARCHIVE | — | Historical evidence or one-off investigation. |
| `test_curl.cmd` | 239 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_db_connect.py` | 901 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_deduplication.py` | 4572 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_docker_path.py` | 1026 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_end_to_end_assistant.py` | 1596 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `test_forced_correlation.py` | 5851 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_forced_rollback.py` | 2610 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_fuse_audit.py` | 1904 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_fuse_escalation.py` | 5028 | ARCHIVE ⚠DESTRUCTIVE | WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_gemini_response.py` | 674 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_group_satcat.py` | 2286 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_guidance_clean.py` | 6412 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_guidance_fix.py` | 5754 | ARCHIVE ⚠DESTRUCTIVE | WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_http.py` | 806 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_mapping_variants.py` | 615 | KEEP | — | Pure SATCAT type-mapping cases. Promote to tests/ingestion/. |
| `test_master.py` | 9721 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_noproxy.py` | 2355 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_open_meteo.py` | 612 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_out.txt` | 731 | REMOVE | — | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_pg_direct.py` | 571 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_phase1_tle_age.py` | 3186 | ARCHIVE | DB  | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase2.py` | 7058 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase2_sites.py` | 471 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase3.py` | 3195 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase4.py` | 5615 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase5.py` | 3248 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase6.py` | 2266 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase7.py` | 2881 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase8.py` | 2365 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_phase8_9.py` | 2192 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_physics_analysis.py` | 4830 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_physics_validation.py` | 2354 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_plan_endpoints.py` | 4866 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_probe_sync.py` | 3044 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_pslv_sso_run.py` | 3176 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_psql_subprocess.py` | 718 | REMOVE | DB  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_report_gen.py` | 670 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `test_satcat_fetch.py` | 4858 | ARCHIVE ⚠DESTRUCTIVE | DB NET  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `test_satcat_scheduler.py` | 1978 | ARCHIVE | — | Historical evidence or one-off investigation. |
| `test_sgp4_vectorized.py` | 1800 | KEEP | — | Pure SGP4 scalar vs vectorized check, no DB or network. Promote to tests/science/. |
| `test_single_csv.py` | 1163 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_single_opt.py` | 5263 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `test_task1_endpoints.py` | 6123 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_task1_fast.py` | 3301 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_task1_file_only.py` | 2506 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_task1_pyhttpx.py` | 2876 | REMOVE | NET  | Connectivity/endpoint probe, duplicate variant, or regenerable output. No unique knowledge. |
| `test_tier_fetch_behavior.py` | 1040 | ARCHIVE | NET  | Historical evidence or one-off investigation. |
| `test_watch_radius.py` | 4145 | ARCHIVE | — | Historical evidence or one-off investigation. |
| `tle_fix_and_overlap_results.txt` | 1357 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `v2_db_report.json` | 991 | ARCHIVE | — | Generated output; evidence for a past phase. |
| `verify_all_tasks.py` | 4972 | ARCHIVE ⚠DESTRUCTIVE | WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `verify_baseline.py` | 1014 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `verify_brief5_all.py` | 4160 | ARCHIVE ⚠DESTRUCTIVE | DB WRITE  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `verify_fast.py` | 2706 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `verify_fixes.py` | 3697 | ARCHIVE | NET STARTS_APP  | Historical evidence or one-off investigation. |
| `verify_phase2_all.py` | 5292 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `verify_phase3.py` | 4353 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `verify_phase4.py` | 6372 | ARCHIVE | — | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `verify_phases_2_3.py` | 2383 | ARCHIVE | DB  | Vehicle-simulator / Plan V3–V4 verification. Simulator is parked, so archive alongside it. |
| `verify_speed.py` | 1548 | ARCHIVE ⚠DESTRUCTIVE | NET STARTS_APP  | Mutates DB or starts app. Keep as a record of what was done to the DB; never execute. |
| `verify_test_data.py` | 1600 | ARCHIVE | DB  | Historical evidence or one-off investigation. |
| `verify_tier_counts.py` | 2684 | ARCHIVE | — | Historical evidence or one-off investigation. |

## Repository root (42 files)

| File(s) | Class | Destination | Reason |
|---|---|---|---|
| `Dockerfile`, `docker-compose.yml`, `requirements.txt`, `.gitignore`, `.dockerignore` | KEEP | root | Build/runtime configuration. |
| `db_round2.sql` | KEEP | `tools/db/` | Read-only (SELECT-only) DB health query set. |
| `audit_error.txt`, `audit_output.json`, `audit_step1.py`, `compare_*.py/json/txt`, `do_compare.py`, `run_all_v2_verification.py`, `run_v2_tests.py`, `run_test1.py`, `verification_results.txt`, `db_health_report.md`, `round2.txt`, `check_environment.bat` | ARCHIVE | `docs/internal/archive/root_2026/` | Earlier audit/verification runs and their outputs. |
| `fast_calc.py`, `mini.py`, `run_audit.bat`, `fix_guidance_test.py`, `run_plan_audit_direct.py`, `run_test.py`, `test_option_a.py`, `test_option_a_result.txt`, `test_physics_telemetry.py`, `test_run.py`, `sim_test.js`, `sim_result.txt` | ARCHIVE | `docs/internal/archive/root_2026/` | Vehicle-simulator experiments (simulator is parked). |
| `tmp_db_test.py`, `tmp_port.py`, `tmp_port_check.py`, `tmp_try_conn.py`, `run.js`, `server.js` | REMOVE | `_to_delete/root/` | Port/connection probes and process-spawn helpers. |
| `project-tree.txt`, `structure.txt` | REMOVE | `_to_delete/root/` | Regenerable 3.7 MB directory listings (never tracked). |
| `ephemeris_report.zip` | REMOVE | `_to_delete/root/` | Duplicate of the `ephemeris_report/` bundle. |
| `celestrak_queries.log`, `ingestion_details.log`, `background_status.txt`, `ingestion_profile.txt`, `satcat_daily_status.txt` | runtime log | `logs/legacy/` | Evidence of CelesTrak throttling (gitignored, kept). |
| `ephemeris_backup.sql` (380 MB) | backup | `D:\Downloads\backups\` | Moved in Step 0; sha256 verified. |

## Other moves

| From | To | Reason |
|---|---|---|
| `ingestion/ingest_v2.py`, `ingest_v2_fast.py`, `ingest_v2_local.py`, `run_local_v2.py` | `docs/internal/archive/ingestion_v2/` | Unused one-off `entities_v2` migration scripts with hard-coded DB URL and `tmp/` paths. |
| `ephemeris_report/` | `archive/ephemeris_report_bundle_2026-11-18/` | Portable copy of `docs/internal/audit_2026-11/`; `docs/internal/audit_2026-11/` stays the source of truth. |
