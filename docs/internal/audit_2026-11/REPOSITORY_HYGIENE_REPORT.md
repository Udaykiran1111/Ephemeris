# Repository hygiene and safe-cleanup baseline

## Result

**No existing project files were deleted, moved, or edited.** The requested audit rules require an initial inventory and explicit approval for ambiguous material. This repository has no `.git` directory, so tracked/untracked/ignored status cannot be established and deletion confidence is lower than usual.

## Inventory observed

Excluding `venv`, `frontend/node_modules`, `chroma_data`, and Git internals, the scan counted:

| Area | Files | Approximate bytes |
|---|---:|---:|
| `backend` | 106 | 908,220 |
| `database` | 2 | 8,400 |
| `frontend` | 70 | 1,818,120 |
| `ingestion` | 29 | 178,143 |
| repository root | 46 | 10,090,874 |
| `tmp` | 170 | 7,867,061 |
| **Total counted** | **423** | **20,870,818** |

The name/extension-based scan found 158 potential generated/test/log/report candidates. That number is a review queue, **not** a deletion list.

## Test/script inventory finding

There is no formal `tests/` directory, pytest configuration, or test script in `frontend/package.json`. The `tmp` directory contains approximately 60 files named `test_*.py` as well as numerous `run_*`, `verify_*`, diagnostic scripts, generated JSON/text/PDF output, and direct database utilities. Several can contact databases, feeds, APIs, or alter state. They must not be batch-run or removed by filename alone.

Examples that need manual classification before any cleanup:

* `tmp/test_sgp4_vectorized.py`, `tmp/test_physics_validation.py`, `tmp/test_conjunction_before_after.py` — may preserve scientific regression knowledge.
* `tmp/test_db_connect.py`, `tmp/test_pg_direct.py`, `tmp/run_real_scan.py`, `tmp/reclassify_live_db.py`, `tmp/cleanup_test_alerts.py` — potentially interact with live/local data; do not execute or delete without review.
* `tmp/mission_report_test.pdf`, `tmp/test_case_5_report.pdf`, `tmp/*.json`, `tmp/*.txt` — likely generated evidence, but provenance is not known.
* root `celestrak_queries.log` (~1.8 MB), `ingestion_details.log`, `project-tree.txt`, `structure.txt`, and previous audit outputs — likely generated artifacts but may be useful baseline evidence.

## Classification and recommendation

| Category | Status | Recommendation |
|---|---|---|
| Source, schema, migrations, dependency files | Protected | KEEP. |
| Existing test-like scripts | Ambiguous | KEEP until each script is mapped to a documented test matrix. |
| Logs/reports/output files | Probably generated but evidentiary | ARCHIVE after approval, not delete now. |
| `frontend/dist` produced by this audit build | Regenerable | Candidate for removal only after confirmation that it is not intentionally checked in/distributed. |
| Python `__pycache__` created by `compileall` | Regenerable | Safe generated artifact; retained so the audit leaves no hidden cleanup side effect. |
| `venv`, `node_modules`, `chroma_data` | Environment/runtime data | Do not remove; potentially costly or data-bearing. |

## Cleanup plan requiring approval

1. Put formal reusable tests under `tests/` with a single runner and document external dependencies.
2. Move one-off evidence scripts/results from `tmp` into dated audit archives, preserving the command/input/result relationship.
3. Review each generated artifact with its owner; then remove only explicitly approved items.
4. Add a narrowly scoped `.gitignore` only after source control is restored/initialized; do not conceal fixtures, scientific vectors, reports, OEM samples, or migration files.
5. Re-run Python tests, frontend build, and DB health checks after any accepted cleanup.

## No automatic deletion rationale

The repository’s history and file ownership cannot be validated without Git metadata. Several temporary names refer to real database and scientific work. Deleting them could erase the only reproduction artifact for an issue or a previous source of truth. The correct next action is a path-by-path review, not broad deletion.
